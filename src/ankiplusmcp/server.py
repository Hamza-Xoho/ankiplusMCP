"""Typed stdio MCP facade. Collection operations stay in the official Anki MCP."""
import base64
from functools import wraps
import importlib.metadata
import inspect
import json
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import unquote, urlparse
import anyio
from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent, ImageContent, ToolAnnotations
from pydantic import Field, ValidationError
from cards.common.errors import CardsError
from .models import Card, Region, Finding, ExternalResult
from .store import DomainError
from .service import Service
from . import settings, doctor, updates

Workspace = Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,80}$')]
Offset = Annotated[int, Field(ge=0)]
Limit = Annotated[int, Field(ge=1,le=100)]
Revision = Annotated[int, Field(ge=0)]
Ids = list[Annotated[str,Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$')]] | None

COMPANION_REFERENCES=('card-quality','existing-card-selection','reviewing-existing-cards','diagram-cards','textbook-library','refactoring-a-deck')
GUIDANCE_TOPICS=('overview','companion',*COMPANION_REFERENCES,'quality','maintainer','student')
GuidanceTopic=Literal['overview','companion','card-quality','existing-card-selection','reviewing-existing-cards','diagram-cards','textbook-library','refactoring-a-deck','quality','maintainer','student']
COMPANION_NOTE=('<!-- Served by the AnkiPlus MCP. Links to references/<name>.md below are available as '
                'get_guidance topics with the same name (for example topic "card-quality"). -->\n')
# Bridged hosts (remote-device proxies, some non-Claude harnesses) drop MCP server instructions, so the
# pointer to the companion guidance also rides in entry-point results and descriptions, which always arrive.
GUIDANCE_HINT=('If the ankiplusmcp companion skill is not loaded in this session, call get_guidance topic "companion" '
               'before choosing, writing or reviewing cards.')


def _ocr_status():
    from cards.extract import ocr
    try: engine=ocr.backend()
    except Exception as exc: return {'available':False,'engine':None,'detail':str(exc)}
    ok,detail=doctor.describe_ocr()
    return {'available':ok,'engine':engine,'detail':detail}


class API:
    def __init__(self, service): self.s=service

    def capabilities(self) -> dict:
        """Inspect supported helpers, installed prerequisites and the separate Anki MCP dependency. If the ankiplusmcp companion skill is not loaded, read get_guidance topic "companion" before card work."""
        dependencies={}
        for name in ('mcp','PyMuPDF','pillow','playwright'):
            try: dependencies[name]=importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError: dependencies[name]=None
        browser=doctor.resolve_browser(self.s.browser)
        return {'server':'ankiplusmcp','guidance':GUIDANCE_HINT,'version':importlib.metadata.version('ankiplusmcp'),'transport':'stdio',
                'anki_connection':'separate_host_dependency','anki_operations':False,
                'dependencies':dependencies,'ocr':_ocr_status(),'tesseract_available':doctor.have('tesseract'),'chromium_available':browser is not None,'browser':browser,
                'guidance_topics':list(GUIDANCE_TOPICS),
                'source_roots':[str(p) for p in (self.s.store.source_roots or ())],
                'source_roots_origin':self.s.store.source_roots_origin,
                'profile':{'name':self.s.profile.name,'note_type':self.s.profile.note_type,'tag_root':self.s.profile.tag_root},
                'updates':updates.status(),
                'long_operations':'extract_source, ocr_image and render_cards return jobs; use get_job.',
                'missing_dependency_remedy':doctor.FIXES,
                'library':self.s.library.summary()}

    def _flag_setup(self, result: dict) -> dict:
        if self.s.library.summary()['setup_needed']: result={**result,'setup_needed':True,'guidance':SETUP_GUIDANCE}
        return result

    def library_status(self) -> dict:
        """Show the textbook library: setup state, each book with its mapped/parsed progress and searchability, a plain-words reading-time estimate, and anything the student must do, in plain sentences to pass on."""
        self.s.library.refresh()
        return self._flag_setup(self.s.library.status())

    def save_library_settings(self, study_mode: Literal['slides','books','both'] | None=None,
                              conflict_rule: Literal['slides','book','ask'] | None=None,
                              current_subjects: Annotated[list[Annotated[str,Field(min_length=1,max_length=60)]],Field(max_length=20)] | None=None,
                              parser: Literal['local','llamaparse'] | None=None) -> dict:
        """Save the student's textbook-library setup answers (only the fields given change). Setting study_mode first also sets the conflict rule: slides for 'slides', book for 'books'; for 'both' ask the student which wins. Cannot add folders; the Books folder is chosen in the host's settings. Returns the library status."""
        try: return self.s.library.save_settings(study_mode=study_mode,conflict_rule=conflict_rule,current_subjects=current_subjects,parser=parser)
        except ValueError as exc: raise DomainError('SETTINGS',str(exc),'Use one of the listed values.') from exc

    def library_map(self, book: Annotated[str,Field(min_length=1,max_length=200)], section: Annotated[str,Field(max_length=40)] | None=None,
                    depth: Annotated[int,Field(ge=1,le=4)]=2, offset: Offset=0,
                    limit: Annotated[int,Field(ge=1,le=200)]=100) -> dict:
        """Read a book's heading tree (book id or title fragment), or the subtree of one heading id, with PDF and printed pages and parse state. depth counts heading levels: for the whole book, 1 = top-level chapters only, 2 = chapters and their sections; with a section, the section itself plus up to depth levels below it. Paginated; use next_offset."""
        self.s.library.refresh()
        return self._flag_setup(self.s.library.map(book,section,depth,offset,limit))

    def search_library(self, query: Annotated[str,Field(min_length=1,max_length=200)], book: Annotated[str,Field(max_length=200)] | None=None,
                       offset: Offset=0, limit: Annotated[int,Field(ge=1,le=50)]=20) -> dict:
        """Keyword search across textbook headings, figure captions and page text: book, section path, printed page and a short snippet. Headings rank first."""
        self.s.library.refresh()
        return self._flag_setup(self.s.library.search(query,book,offset,limit))

    def read_section(self, book: Annotated[str,Field(min_length=1,max_length=200)], section: Annotated[str,Field(max_length=40)] | None=None,
                     pages: Annotated[str,Field(max_length=40)] | None=None, offset: Offset=0,
                     limit: Annotated[int,Field(ge=1,le=24000)]=12000) -> dict:
        """Read one textbook section (heading id from library_map) or a page range ("1040-1052" printed, "pdf:12-20" PDF pages), with [p. N] printed page markers. Bounded; use next_offset."""
        self.s.library.refresh()
        return self._flag_setup(self.s.library.read(book,section,pages,offset,limit))

    def list_book_figures(self, book: Annotated[str,Field(min_length=1,max_length=200)], section: Annotated[str,Field(max_length=40)] | None=None,
                          offset: Offset=0, limit: Annotated[int,Field(ge=1,le=100)]=20) -> dict:
        """List a textbook's figure captions (optionally within one section id from library_map) with PDF and printed pages. Each figure id works with get_book_figure."""
        self.s.library.refresh()
        return self._flag_setup(self.s.library.figures(book,section,offset,limit))

    def get_book_figure(self, workspace: Workspace, figure: Annotated[str,Field(min_length=1,max_length=200)],
                        zoom: Annotated[int,Field(ge=1,le=6)]=3) -> dict:
        """Save a textbook figure (id from list_book_figures) as a PNG artifact in the workspace: its largest image, or the whole page. Then use get_image, ocr_image or build_occlusion on it."""
        self.s.library.refresh()
        return self.s.get_book_figure(workspace,figure,zoom)

    def start_overnight_reading(self) -> dict:
        """Set up overnight reading of the textbooks (a macOS background helper that reads on the charger at night), and start a short first pass now so the student can click Allow on any Mac access prompt. Off macOS or when it cannot be set up, books are read while Claude is open instead. Pass the message on as written."""
        return self.s.library.start_overnight_reading()

    def get_guidance(self, topic: GuidanceTopic='overview') -> dict:
        """Read card-making guidance. 'companion' is the full AnkiPlus companion skill (read it first for card work if no ankiplusmcp skill is loaded); its references are the other companion topics. No prescribed tool sequence."""
        from cards.review.packets import TEMPLATES
        here=Path(__file__).parent
        if topic=='overview': text=(here/'guidance'/'SKILL.md').read_text()
        elif topic=='companion': text=COMPANION_NOTE+(here/'companion'/'SKILL.md').read_text()
        elif topic in COMPANION_REFERENCES: text=(here/'companion'/'references'/f'{topic}.md').read_text()
        elif topic=='quality': text=(TEMPLATES/'house-style.md').read_text()
        else: text=(TEMPLATES/topic/'rubric.md').read_text()
        return {'topic':topic,'text':text[:24000],'optional':True}

    def create_workspace(self, mode: Literal['lecture','cards']='cards', source_path: str | None=None,
                         text: Annotated[str,Field(max_length=1000000)] | None=None,
                         cards: Annotated[list[Card],Field(max_length=500)] | None=None) -> dict:
        """Create an isolated workspace from a local source, pasted text, or existing cards supplied by Anki MCP. Returns its explicit ID. If the ankiplusmcp companion skill is not loaded, read get_guidance topic "companion" before card work."""
        w=self.s.store.create(mode,source_path,text)
        if cards: self.s.save_cards(w['id'],[c.model_dump() for c in cards],0)
        return self.get_workspace(w['id'])

    def list_workspaces(self, offset: Offset=0, limit: Limit=20) -> dict:
        """List resumable workspaces; no global active-workspace pointer is used. If the ankiplusmcp companion skill is not loaded, read get_guidance topic "companion" before card work."""
        return {**self.s.store.list(offset,limit),'guidance':GUIDANCE_HINT}

    def get_workspace(self, workspace: Workspace) -> dict:
        """Read workspace mode, source provenance and revision for mutation preconditions."""
        return {**self.s.store.get(workspace),'guidance':GUIDANCE_HINT}

    def extract_source(self, workspace: Workspace, slides: str | None=None) -> dict:
        """Extract a PDF/text/Markdown source and OCR embedded figures. Optional slides use 1-based ranges such as 2-5,8. Returns a job ID."""
        return self.s.extract_source(workspace,slides)

    def read_source(self, workspace: Workspace, slides: str | None=None, offset: Offset=0,
                    limit: Annotated[int,Field(ge=1,le=24000)]=12000) -> dict:
        """Read bounded extracted source slices with slide references. Extract the source first; use next_offset to continue."""
        return self.s.read_source(workspace,slides,offset,limit)

    def search_source(self, workspace: Workspace, query: Annotated[str,Field(min_length=1,max_length=200)], offset: Offset=0, limit: Limit=20) -> dict:
        """Search extracted text case-insensitively; return matching lines and slide numbers."""
        return self.s.search_source(workspace,query,offset,limit)

    def get_page_image(self, workspace: Workspace, page: Annotated[int,Field(ge=1,le=500)]) -> dict:
        """Rasterize one source PDF page as an artifact. Fetch it with get_image to inspect it."""
        return self.s.get_page_image(workspace,page)

    def list_figures(self, workspace: Workspace, offset: Offset=0, limit: Limit=20,
                     detail: Literal['compact','full']='compact') -> dict:
        """List extracted figures: ID, slide, crop artifact, distinct label texts and a quality verdict (compact, the default), or every OCR region with its bounding box (detail "full"). get_figure returns one figure's full record."""
        return self.s.list_figures(workspace,offset,limit,detail)

    def get_figure(self, workspace: Workspace, figure_id: str) -> dict:
        """Resolve an exact figure ID from list_figures; use get_image on the returned artifact."""
        return self.s.get_figure(workspace,figure_id)

    def import_image(self, workspace: Workspace, path: str) -> dict:
        """Copy an image from a configured source root into workspace media for OCR, occlusion or card previews."""
        return self.s.import_image(workspace,path)

    def ocr_image(self, workspace: Workspace, artifact: str, min_conf: Annotated[float,Field(ge=0,le=100)]=20,
                  min_len: Annotated[int,Field(ge=1,le=100)]=2, group: bool=True,
                  pad: Annotated[float,Field(ge=0,le=.1)]=.004) -> dict:
        """OCR a workspace image into fractional label regions, grouping repeated labels by default. Returns a job; inspect its JSON artifact and the image."""
        return self.s.ocr_image(workspace,artifact,min_conf,min_len,group,pad)

    def build_occlusion(self, workspace: Workspace, artifact: str,
                        regions: Annotated[list[Region],Field(min_length=1,max_length=500)],
                        mode: Literal['one','all']='one', keep: list[int] | None=None) -> dict:
        """Build Anki image-occlusion fields and a mask preview from selected fractional rectangles. Does not save a card or write to Anki."""
        return self.s.build_occlusion(workspace,artifact,[r.model_dump(exclude_none=True) for r in regions],mode,keep)

    def export_figures(self, workspace: Workspace, pages: str | None=None,
                       zoom: Annotated[float,Field(ge=.5,le=6)]=4,
                       min_frac: Annotated[float,Field(ge=0,le=1)]=.05, whole_page: bool=False, native: bool=False) -> dict:
        """Export PDF image placements at OCR resolution, or whole pages for vector diagrams. native=true saves each embedded image at its own resolution (the textbook figure a slide shows, best for occlusion and backs), falling back to rendering where an image can't be decoded. Adjustable zoom/area threshold; returns a job."""
        return self.s.export_figures(workspace,pages,zoom,min_frac,whole_page,native)

    def prepare_media(self, workspace: Workspace, artifact: str,
                      filename: Annotated[str,Field(min_length=1,max_length=200)],
                      crop: Annotated[list[Annotated[float,Field(ge=0,le=1)]],Field(min_length=4,max_length=4)] | None=None,
                      max_px: Annotated[int,Field(ge=200,le=2000)]=900,
                      quality: Annotated[int,Field(ge=50,le=95)]=85, replace: bool=False) -> dict:
        """Turn a workspace image (slide or book figure, page render) into a back-of-card image: optional fractional crop [left, top, right, bottom], scaled to fit about half a phone screen, saved as JPEG under a stable lower-case name (course_discipline_subject). Returns the card media entry and the <img> tag. Does not write to Anki."""
        return self.s.prepare_media(workspace,artifact,filename,crop,max_px,quality,replace)

    def get_note_type_kit(self, existing_css: Annotated[str,Field(max_length=200000)] | None=None) -> dict:
        """The AnkiPlus Cloze note type (AnKing Step look): name, fields, templates and CSS in the shape the Anki MCP create_model takes. Pass a note type's current CSS (from the Anki MCP model_styling) as existing_css to learn whether it already has this look and whether it is up to date. Read-only; creating or restyling is the Anki MCP's job and needs the student's OK for any note type they already have."""
        from .style import note_type_kit
        return note_type_kit(existing_css)

    def save_snapshot(self, workspace: Workspace, label: Workspace,
                      notes: Annotated[list[dict],Field(min_length=1,max_length=2000)],
                      cards: Annotated[list[dict],Field(max_length=10000)] | None=None) -> dict:
        """Before refactoring notes, keep their current state as the reversible "before": notes is the Anki MCP notes_info output (full fields, not excerpts), cards optionally its cards_stats records. One snapshot per label (for example a lecture code)."""
        return self.s.save_snapshot(workspace,label,notes,cards)

    def compare_readback(self, workspace: Workspace, label: Workspace,
                         notes: Annotated[list[dict],Field(min_length=1,max_length=2000)],
                         cards: Annotated[list[dict],Field(max_length=10000)] | None=None,
                         media_names: Annotated[list[str],Field(max_length=100000)] | None=None,
                         required_tags: Annotated[list[str],Field(max_length=20)] | None=None,
                         changed_answers_ok: Annotated[list[int],Field(max_length=2000)] | None=None) -> dict:
        """After writing, compare the notes read back from the Anki MCP with the snapshot: changed or lost cloze answers, card counts, missing tags (any of required_tags), studied cards that became new, images not in media_names (from get_media_files_names), and back length before and after. changed_answers_ok lists note IDs the student approved a question change for."""
        return self.s.compare_readback(workspace,label,notes,cards,media_names,required_tags,changed_answers_ok)

    def measure_usage(self, workspace: Workspace, transcript: str) -> dict:
        """Optional Claude Code JSONL usage/waste diagnostic from an explicitly supplied allowed path. No history auto-discovery; not needed for card work."""
        return self.s.measure_usage(workspace,transcript)

    def resolve_target(self, filename: str='', course: str | None=None, number: Annotated[int,Field(ge=1,le=999)] | None=None,
                       title: str | None=None, subject: str | None=None, system: str | None=None,
                       existing_decks: list[str] | None=None, legacy: bool=False) -> dict:
        """Suggest lecture deck identity/tags from filename or explicit course/number/title. Supply deck names from Anki MCP to detect reuse. No deck is created."""
        return self.s.resolve_target(filename,course,number,title,subject,system,existing_decks,legacy)

    def save_cards(self, workspace: Workspace, cards: Annotated[list[Card],Field(min_length=1,max_length=500)], expected_revision: Revision | Literal['latest']) -> dict:
        """Atomically replace workspace cards with typed drafts or existing-note snapshots. expected_revision is the current revision, or \"latest\" when the call carries the whole card set (extraction, renders and other jobs also advance the revision, so a number read earlier can go stale). Existing-note updates require note_id."""
        return self.s.save_cards(workspace,[c.model_dump() for c in cards],expected_revision)

    def get_cards(self, workspace: Workspace, ids: Ids=None, offset: Offset=0, limit: Limit=20) -> dict:
        """Read a bounded card selection and current revision. For large fields use smaller pages or read_artifact on cards.json."""
        return self.s.get_cards(workspace,ids,offset,limit)

    def save_omissions(self, workspace: Workspace, omissions: Annotated[list[dict],Field(max_length=500)], expected_revision: Revision) -> dict:
        """Record deliberate lecture omissions as objects with positive slide and reason. Coverage checking may account for them."""
        return self.s.save_omissions(workspace,omissions,expected_revision)

    def check_cards(self, workspace: Workspace, ids: Ids=None, house_style: bool=False, coverage: bool=False, look: bool=False) -> dict:
        """Check technical card validity independently; optionally check ColdRecall style, extracted lecture coverage, or (look=true) warnings where a cloze drifts from the AnKing look: no bold subject, more than two blanks, a long back, source talk in the back, no source footer. Does not judge factual truth."""
        return self.s.check_cards(workspace,ids,house_style,coverage,look)

    def render_cards(self, workspace: Workspace, ids: Ids=None,
                     front: Annotated[str,Field(max_length=30000)] | None=None,
                     back: Annotated[str,Field(max_length=30000)] | None=None,
                     css: Annotated[str,Field(max_length=50000)] | None=None,
                     per_sheet: Annotated[int,Field(ge=1,le=16)]=8,
                     desktop_sample: Annotated[int,Field(ge=0,le=10)]=0, light: bool=False) -> dict:
        """Render selected cards into inert previews/contact sheets. Accept supplied note-type templates/CSS or card question/answer HTML. Returns a job."""
        return self.s.render_cards(workspace,ids,front,back,css,per_sheet,desktop_sample,light)

    def prepare_review(self, workspace: Workspace, scope: Literal['content','visual']='content', ids: Ids=None) -> dict:
        """Prepare an optional content or visual-only bundle. Visual bundles omit fields and sources and require current previews. Host chooses reviewers."""
        return self.s.prepare_review(workspace,scope,ids)

    def submit_review(self, workspace: Workspace, reviewer: str,
                      findings: Annotated[list[Finding],Field(max_length=1000)], expected_revision: Revision) -> dict:
        """Save typed reviewer findings and proposed field rewrites without changing cards. Reviewer identity is caller-supplied, not verified."""
        return self.s.submit_review(workspace,reviewer,[f.model_dump() for f in findings],expected_revision)

    def apply_changes(self, workspace: Workspace, review_id: Workspace, expected_revision: Revision, ids: Ids=None, apply: bool=False) -> dict:
        """Preview selected review rewrites as a diff; set apply=true to save them against current revision. Rejects stale reviews and conflicting fields."""
        return self.s.apply_changes(workspace,review_id,expected_revision,ids,apply)

    def prepare_write(self, workspace: Workspace, expected_revision: Revision, ids: Ids=None) -> dict:
        """Prepare validated create/update batches, media/import files and suspension intentions for the official Anki MCP. Performs zero collection operations."""
        return self.s.prepare_write(workspace,expected_revision,ids)

    def record_external_results(self, workspace: Workspace, plan_id: Workspace,
                                results: Annotated[list[ExternalResult],Field(max_length=1000)], expected_revision: Revision) -> dict:
        """Record actual responses/evidence supplied by the host after official Anki MCP calls. Replaces this plan's supplied results; does not verify independently."""
        return self.s.record_external_results(workspace,plan_id,[r.model_dump() for r in results],expected_revision)

    def get_report(self, workspace: Workspace) -> dict:
        """Summarize planned actions, caller-reported results, ambiguity and stale plans. Never claims AnkiPlus performed collection writes."""
        return self.s.get_report(workspace)

    def list_artifacts(self, workspace: Workspace, offset: Offset=0, limit: Limit=50) -> dict:
        """List workspace-local source, preview, review and payload artifacts with pagination."""
        return self.s.artifacts(workspace,offset,limit)

    def read_artifact(self, workspace: Workspace, artifact: str, offset: Offset=0,
                      limit: Annotated[int,Field(ge=1,le=24000)]=12000) -> dict:
        """Read a bounded text/JSON artifact by its relative ID; use next_offset for continuation. Does not read arbitrary host files."""
        return self.s.read_artifact(workspace,artifact,offset,limit)

    def get_image(self, workspace: Workspace, artifact: str) -> CallToolResult:
        """Return a workspace preview, figure or page as an MCP image block, resized to at most 1600 pixels per side."""
        data=self.s.image_bytes(workspace,artifact)
        return CallToolResult(content=[ImageContent(type='image',mimeType='image/png',data=base64.b64encode(data).decode())])

    def get_job(self, workspace: Workspace, job_id: Workspace) -> dict:
        """Read persistent queued/running/completed/failed/cancelled/interrupted job state and result artifact references."""
        return self.s.jobs.get(workspace,job_id)

    def cancel_job(self, workspace: Workspace, job_id: Workspace) -> dict:
        """Request cooperative cancellation of extraction/OCR/rendering; native work stops at its next safe boundary."""
        return self.s.jobs.cancel(workspace,job_id)


async def resolve_roots(server, store):
    """Settle unresolved source roots: folders the client offers, else a safe working directory, else none."""
    roots=[]
    try:
        session=server.get_context().session
        if session.client_params and session.client_params.capabilities.roots is not None:
            with anyio.move_on_after(5):
                listed=await session.list_roots()
                roots=[Path(unquote(urlparse(str(r.uri)).path)) for r in listed.roots if str(r.uri).startswith('file://')]
    except Exception:  # a client that cannot answer simply offers no roots
        roots=[]
    if roots:
        store.set_source_roots(roots,'client'); return
    fallback=settings.safe_cwd_root(Path.cwd(),Path.home())
    store.set_source_roots([fallback] if fallback else [],'cwd' if fallback else 'none')


SETUP_GUIDANCE='Run the library setup in get_guidance topic "textbook-library" first.'
INSTRUCTIONS=('Mechanical helpers for making and improving Anki cards from lecture material: extraction, OCR, image occlusion, '
              'checks, previews and write payloads. A separate Anki MCP does every collection read and write. '
              +GUIDANCE_HINT+' Choose tools according to the user request; there is no mandatory pipeline.')


def create_server(service, update_notice=None):
    server=FastMCP('ankiplusmcp', instructions=INSTRUCTIONS+(' '+update_notice if update_notice else ''))
    server._mcp_server.version=importlib.metadata.version('ankiplusmcp')
    read_only={'capabilities','get_note_type_kit','library_status','library_map','search_library','read_section','list_book_figures','get_guidance','list_workspaces','get_workspace','read_source','search_source','list_figures','get_figure','resolve_target','get_cards','check_cards','prepare_review','get_report','list_artifacts','read_artifact','get_image','get_job'}
    for name,method in inspect.getmembers(API(service),predicate=inspect.ismethod):
        if name.startswith('_'): continue
        def wrap(method):
            @wraps(method)
            async def invoke(**kwargs):
                try:
                    if service.store.source_roots is None: await resolve_roots(server,service.store)
                    result=await anyio.to_thread.run_sync(lambda: method(**kwargs))
                    if isinstance(result,CallToolResult): return result
                    encoded=json.dumps(result,ensure_ascii=False,allow_nan=False)
                    if len(encoded)>64000:
                        raise DomainError('RESULT_LIMIT','Result exceeds 64,000 characters.','Reduce limit/select fewer cards, or use paginated read_artifact on the named artifact.')
                    return CallToolResult(content=[TextContent(type='text',text=encoded)],structuredContent=result)
                except (DomainError,CardsError,ValidationError,OSError,ValueError,KeyError) as exc:
                    if isinstance(exc,ValidationError): message=str(exc.errors(include_input=False))[:2000]
                    elif isinstance(exc,DomainError): message=str(exc.message)[:2000]
                    else: message=str(exc)[:2000]
                    error={'code':getattr(exc,'code','INPUT'),'message':message,'remedy':getattr(exc,'remedy','Check the input and available artifacts; retry with corrected values.')}
                    data={'status':'error','error':error}
                    return CallToolResult(isError=True,content=[TextContent(type='text',text=json.dumps(data))],structuredContent=data)
            return invoke
        server.tool(name=name,annotations=ToolAnnotations(readOnlyHint=name in read_only,destructiveHint=False,openWorldHint=False),structured_output=False)(wrap(method))
    return server
