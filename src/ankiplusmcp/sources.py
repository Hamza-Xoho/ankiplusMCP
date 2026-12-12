"""Independent source and figure operations adapting the deterministic toolkit."""
import html
import os
import re
from pathlib import Path
from types import SimpleNamespace
import uuid
from cards.common.paths import Build
from cards.common.source_data import selection
from .store import DomainError, digest
from . import doctor
from .library.catalog import is_placeholder
from .library.pdfmap import printed_page


def _compact_figure(figure):
    """Listing record without OCR geometry: id, slide, crop artifact, distinct label texts and the quality verdict.
    `ocr_labels` stays null while labels are pending, so pending and none-found remain distinguishable."""
    labels = figure.get('ocr_labels')
    texts = None if labels is None else list(dict.fromkeys(r['text'] for r in labels if isinstance(r, dict) and r.get('text')))
    compact = {'fig_id':figure['fig_id'],'slide':figure['slide'],'artifact':figure['artifact'],'labels':texts}
    if figure.get('quality'): compact['quality'] = figure['quality']
    return compact

class Sources:
    def engine(self, workspace):
        return self.store.get(workspace).get("source_engine", "engine")

    def pending_marker(self, workspace):
        """The text-ready marker {'prefix','job'} while its job is queued or running, else None."""
        if not self.store.path(workspace,'source-partial.json').is_file(): return None
        try:
            marker=self.store.read_json(workspace,'source-partial.json')
            try: running=self.jobs.get(workspace,marker['job'])['status'] in ('queued','running')
            except DomainError: running=False
            if running and isinstance(marker['prefix'],str): return marker
            # Its job is gone (killed server, unknown id): behave as if no extraction had started.
            self.store.path(workspace,'source-partial.json').unlink(missing_ok=True)
        except (DomainError,KeyError,TypeError,OSError): pass
        return None

    def published(self, workspace):
        return self.store.path(workspace,self.engine(workspace)+'/source/slides.json').is_file()

    def source_data(self, workspace):
        """(prefix, slides data, labels_pending). A published extraction beats a text-ready marker."""
        prefix=self.engine(workspace)
        marker=None if self.published(workspace) else self.pending_marker(workspace)
        if marker:
            data=self.store.read_json(workspace,marker['prefix']+'/source/slides.partial.json')
            for slide in data['slides']:
                for figure in slide['figures']:
                    figure['ocr_labels']=figure['repeated_labels']=None   # not read yet, unlike []: read, none found
            return marker['prefix'],data,True
        return prefix,self.store.read_json(workspace,prefix+'/source/slides.json'),False

    def require_extraction(self, workspace, needs):
        """Refuse, retryably, while only the early text exists and no finished extraction is published."""
        marker=None if self.published(workspace) else self.pending_marker(workspace)
        if marker:
            raise DomainError('LABELS_PENDING',f'Figure labels are still being read by job {marker["job"]}; {needs} needs the finished extraction.',
                              'Wait until get_job reports that job completed, then retry.')

    def extract_source(self, workspace, slides=None):
        manifest = self.store.get(workspace)
        if not manifest['source']: raise DomainError('SOURCE', 'Workspace has no source.', 'Create a lecture workspace with a source or pasted text.')
        def run(cancel, report):
            from cards import extract
            # 1. Under the lock: reuse a matching earlier extraction.
            with self.store.lock(workspace):
                state = self.store.get(workspace)
                path = Path(state['source']['path']); sha = state['source']['sha256']
                if cancel(): raise DomainError('CANCELLED','Cancelled.')
                if digest(path) != sha: raise DomainError('SOURCE_CHANGED','Source snapshot changed.')
                previous=state.get('source_engine')
                if previous and self.store.path(workspace,previous+'/source/slides.json').is_file():
                    cached=self.store.read_json(workspace,previous+'/source/slides.json')
                    required=['map.md','objectives.json','slides_summary.json','occlusion_candidates.json']+[f['file'] for slide in cached.get('slides',[]) for f in slide.get('figures',[])]
                    if (cached.get('source_sha256')==sha and cached.get('selection')==slides
                            and cached.get('cache_version')==extract.CACHE_VERSION
                            and all(self.store.path(workspace,previous+'/source/'+name).is_file() for name in required)):
                        return {'_committed':True,'cached':True,'slide_count':cached['slide_count'],
                                'map':previous+'/source/map.md','summary':previous+'/source/slides_summary.json',
                                'figures':self._figure_summary(workspace,previous,cached)}
            # 2. No lock: limits, then the slow extraction into a fresh folder.
            if path.suffix=='.pdf':
                import pymupdf
                with pymupdf.open(path) as pdf:
                    if len(pdf)>500: raise DomainError('LIMIT','PDF exceeds 500 pages; split the source.')
                    for page in pdf:
                        if page.rect.width*page.rect.height*16>20_000_000 or max(page.rect.width,page.rect.height)*4>32000:
                            raise DomainError('LIMIT','PDF page exceeds safe 4x raster limits.','Resize the PDF pages before extraction.')
                        for info in page.get_image_info():
                            if info.get('width',0)*info.get('height',0)>20_000_000:
                                raise DomainError('LIMIT','Embedded PDF image exceeds 20 million pixels.')
            prefix=f'extractions/{uuid.uuid4().hex}/engine'
            ready=[]
            # The core has already written the early map (figures marked "labels pending") when text_ready runs.
            early=f'text ready; map readable now at {prefix}/source/map.md; '
            def progress(kind, done, total):
                report(f'slides {done}' if kind=='slides' else (early if ready else '')+f'figures {done}/{total}')
            def text_ready(data):
                # The marker is not a revision: it only lets reads answer from the early text.
                self.store.write_json(workspace,prefix+'/source/slides.partial.json',data)
                self.store.write_json(workspace,'source-partial.json',{'prefix':prefix,'job':getattr(report,'job',None)})
                ready.append(1)
                report(early+f'figures 0/{sum(len(slide["figures"]) for slide in data["slides"])}')
            def clear_marker():
                # Compare-then-remove is not atomic: the worst case is losing a concurrent run's early text, never serving stale data.
                try:
                    if self.store.read_json(workspace,'source-partial.json').get('prefix')==prefix:
                        self.store.path(workspace,'source-partial.json').unlink(missing_ok=True)
                except (DomainError,OSError): pass
            try:
                try: extract.extract_source(path, self.store.path(workspace,prefix), slides, on_progress=progress, should_cancel=cancel, ocr_cache=self.store.root/'.cache'/'ocr', on_text_ready=text_ready)
                except extract.ExtractionCancelled as exc: raise DomainError('CANCELLED','Cancelled.') from exc
                except Exception as exc:
                    # The extractor reports a missing OCR program as its own E24; name the fix instead.
                    if getattr(exc,'code',None)=='E24': _require_ocr()
                    raise
                # 3. Publish: the source must be the one we read.
                with self.store.edit(workspace) as state:
                    if cancel(): raise DomainError('CANCELLED','Cancelled after extraction; cached artifacts may remain.')
                    # Compare with the hash phase 1 checked: that is the file the extractor read.
                    if digest(Path(state['source']['path'])) != sha: raise DomainError('SOURCE_CHANGED','Source snapshot changed.')
                    data = self.store.read_json(workspace,prefix+'/source/slides.json')
                    state['source_engine']=prefix
            finally: clear_marker()
            return {'_committed':True,'slide_count':data['slide_count'], 'map':prefix+'/source/map.md', 'summary':prefix+'/source/slides_summary.json',
                    'figures':self._figure_summary(workspace,prefix,data)}
        return self.jobs.submit(workspace,'extract_source',run)

    def _figure_summary(self, workspace, prefix, data):
        """Figure counts and the top occlusion candidates, so a finished job puts them in front of the model."""
        from cards.extract import candidates
        ranked=self.store.read_json(workspace,prefix+'/source/occlusion_candidates.json')['candidates']
        return dict(candidates.summary(data['slides'],ranked),candidates=prefix+'/source/occlusion_candidates.json')

    def read_source(self, workspace, slides=None, offset=0, limit=12000):
        from cards.source import slice_text
        _, data, pending = self.source_data(workspace)
        numbers = selection(slides,[s['n'] for s in data['slides']])
        text = slice_text(data,numbers)
        return {'text':text[offset:offset+limit], 'total_chars':len(text), 'slides':numbers,
                'next_offset':offset+limit if offset+limit<len(text) else None, **({'labels_pending':True} if pending else {})}

    def search_source(self, workspace, query, offset=0, limit=20):
        _, data, pending = self.source_data(workspace)
        hits = [{'slide':s['n'],'text':line} for s in data['slides'] for line in s['text'].splitlines() if query.casefold() in line.casefold()]
        return {'hits':hits[offset:offset+limit], 'total':len(hits), 'next_offset':offset+limit if offset+limit<len(hits) else None, **({'labels_pending':True} if pending else {})}

    def get_page_image(self, workspace, page):
        from cards.source import page_image
        with self.store.edit(workspace) as state:
            # Pages depend only on the PDF, so the early text's folder serves while labels are pending.
            prefix, data, _ = self.source_data(workspace)
            selection(str(page),[s['n'] for s in data['slides']])
            page_image(Path(state['source']['path']),self.store.path(workspace,f'{prefix}/source/pages/p{page:02d}.png'),page)
        return {'artifact':f'{prefix}/source/pages/p{page:02d}.png'}

    def labels_pending_for(self, workspace, artifact):
        """True when `artifact` lies in an extraction whose figure labels are still being read."""
        marker=self.pending_marker(workspace)
        return bool(marker) and self.store.path(workspace,marker['prefix']) in self.store.path(workspace,artifact).parents

    def list_figures(self, workspace, offset=0, limit=20, detail='compact'):
        prefix, data, pending = self.source_data(workspace)
        figures = [dict(f,slide=s['n'],artifact=prefix+'/source/'+f['file']) for s in data['slides'] for f in s['figures']]
        if detail == 'compact': figures = [_compact_figure(f) for f in figures]
        return {'figures':figures[offset:offset+limit], 'total':len(figures), 'next_offset':offset+limit if offset+limit<len(figures) else None, **({'labels_pending':True} if pending else {})}

    def get_figure(self, workspace, figure_id):
        prefix, data, pending = self.source_data(workspace)
        for slide in data['slides']:
            for figure in slide['figures']:
                if figure['fig_id'] == figure_id: return dict(figure,slide=slide['n'],artifact=prefix+'/source/'+figure['file'],**({'labels_pending':True} if pending else {}))
        raise DomainError('FIGURE','Unknown figure ID.','Use list_figures.')

    def import_image(self, workspace, path):
        with self.store.edit(workspace): artifact = self.store.import_file(workspace,path)
        return {'artifact':artifact}

    def ocr_image(self, workspace, artifact, min_conf=20, min_len=2, group=True, pad=.004):
        _require_ocr()
        self.image_bytes(workspace,artifact)  # verify image and size before OCR
        def run(cancel, report):
            from cards.extract.ocr import extract
            with self.store.edit(workspace):
                if cancel(): raise DomainError('CANCELLED','Cancelled.')
                result = extract(self.store.path(workspace,artifact),min_conf=min_conf,min_len=min_len,group=group,pad=pad)
                name = f'ocr/{uuid.uuid4().hex}.json'; self.store.write_json(workspace,name,result)
                return {'artifact':name, 'region_count':len(result['regions'])}
        return self.jobs.submit(workspace,'ocr_image',run)

    def build_occlusion(self, workspace, artifact, regions, mode='one', keep=None):
        from PIL import Image
        from cards.figures import parse_regions, occlusion_markup, write_images
        if mode not in ('one','all'): raise DomainError('MODE','Use one or all.')
        self.image_bytes(workspace,artifact)
        parsed = parse_regions(regions,','.join(map(str,keep)) if keep is not None else None)
        if not parsed: raise DomainError('REGIONS','Supply at least one region.')
        with self.store.edit(workspace):
            ident = uuid.uuid4().hex
            media, preview = f'media/{ident}.png',f'media/{ident}_preview.png'
            self.store.path(workspace,media).parent.mkdir(exist_ok=True)
            with Image.open(self.store.path(workspace,artifact)) as im:
                write_images(im.convert('RGB'),parsed,self.store.path(workspace,media),self.store.path(workspace,preview))
            # Every field of Anki's stock Image Occlusion note type: the Anki MCP rejects a note missing one.
            result = {'fields':{'Occlusion':occlusion_markup(parsed,mode),'Image':f'<img src="{ident}.png">',
                                'Header':'','Back Extra':'','Comments':''},
                      'media':[{'path':media,'filename':ident+'.png'}], 'preview':preview, 'regions':parsed}
            self.store.write_json(workspace,f'occlusions/{ident}.json',result)
        return result

    def resolve_target(self, filename='', course=None, number=None, title=None, subject=None, system=None, existing_decks=None, legacy=False):
        from cards import target
        if course is not None and number is not None and title:
            result = dict(target.build(course,number,title,subject,system,self.profile.tag_root),confident=True)
        else: result = target.parse(filename,subject,system,self.profile.tag_root)
        result['note_type'] = self.profile.note_type
        if result.get('confident'):
            if legacy: result['deck']=f'{result["course"]}::{result["number"]}. {result["topic"]}'
            result['create_deck'] = result['deck'] not in (existing_decks or [])
        return result

    def export_figures(self, workspace, pages=None, zoom=4, min_frac=.05, whole_page=False, native=False):
        source=self.store.get(workspace)['source']
        if not source or Path(source['path']).suffix!='.pdf': raise DomainError('SOURCE','Figure export requires a PDF.')
        def run(cancel, report):
            import pymupdf
            with self.store.edit(workspace):
                prefix=f'exports/{uuid.uuid4().hex}'; figures=[]
                with pymupdf.open(source['path']) as doc:
                    if len(doc)>500: raise DomainError('LIMIT','PDF exceeds 500 pages.')
                    for number in selection(pages,list(range(1,len(doc)+1))):
                        if cancel(): raise DomainError('CANCELLED','Cancelled.')
                        page=doc[number-1]; area=max(1,abs(page.rect.get_area()))
                        rects=[page.rect] if whole_page else list({tuple(r):r for im in page.get_images(full=True) for r in page.get_image_rects(im[0]) if abs(r.get_area())/area>=min_frac}.values())
                        if native and not whole_page:
                            done=_native_images(doc,page,number,area,min_frac,prefix,self.store,workspace)
                            if done is not None:
                                figures.extend(done); continue
                        for index,rect in enumerate(sorted(rects,key=lambda r:-abs(r.get_area())),1):
                            if rect.width*rect.height*zoom**2>20_000_000: raise DomainError('LIMIT','Raster exceeds 20 million pixels.','Reduce zoom.')
                            relative=f'{prefix}/p{number:03d}_fig{index}.png'
                            path=self.store.path(workspace,relative); path.parent.mkdir(parents=True,exist_ok=True)
                            pix=page.get_pixmap(clip=rect,matrix=pymupdf.Matrix(zoom,zoom),alpha=False); pix.save(path)
                            figures.append({'artifact':relative,'slide':number,'width':pix.width,'height':pix.height})
                self.store.write_json(workspace,prefix+'/manifest.json',figures)
                return {'figures':figures,'manifest':prefix+'/manifest.json'}
        return self.jobs.submit(workspace,'export_figures',run)

    def prepare_media(self, workspace, artifact, filename, crop=None, max_px=900, quality=85, replace=False):
        """Turn a workspace image into an Extra-ready JPEG under a stable Anki media name."""
        from PIL import Image
        stem=re.sub(r'[^a-z0-9_-]+','_',Path(filename).stem.lower()).strip('_-')
        if not stem: raise DomainError('INPUT','Filename needs letters or digits.','Use a name like med231_an_tensor_veli_palatini.')
        name=f'{stem[:190]}.jpg'; relative=f'media/{name}'
        source=self.store.path(workspace,artifact)
        if not source.is_file(): raise DomainError('ARTIFACT','Image artifact not found.','Use list_artifacts or a figure artifact.')
        with Image.open(source) as image:
            if image.width*image.height>40_000_000: raise DomainError('LIMIT','Image exceeds 40 million pixels.')
            image=image.convert('RGBA') if image.mode in ('P','LA','RGBA') else image.convert('RGB')
            if image.mode=='RGBA':
                flat=Image.new('RGB',image.size,'white'); flat.paste(image,mask=image.split()[3]); image=flat
            if crop:
                x0,y0,x1,y1=crop
                if not (0<=x0<x1<=1 and 0<=y0<y1<=1): raise DomainError('INPUT','crop is [left, top, right, bottom] as fractions, left<right, top<bottom.')
                image=image.crop((round(x0*image.width),round(y0*image.height),round(x1*image.width),round(y1*image.height)))
            image.thumbnail((max_px,max_px))
            import io
            buffer=io.BytesIO(); image.save(buffer,'JPEG',quality=quality,optimize=True); data=buffer.getvalue()
        with self.store.edit(workspace):
            target=self.store.path(workspace,relative)
            if target.exists() and target.read_bytes()!=data and not replace:
                raise DomainError('MEDIA',f'{name} already exists with other content.','Choose another name, or pass replace=true if this is meant to supersede it.')
            target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(data)
            width,height=image.size
        return {'artifact':relative,'media':{'path':relative,'filename':name},'img':f'<img src="{name}">',
                'width':width,'height':height,'bytes':len(data),
                'next':'Add media to the card and the img tag to its back; prepare_write lists it, or store it with the Anki MCP store_media_file.'}

    def get_book_figure(self, workspace, figure, zoom=3):
        """Render a textbook figure's page (its largest image when there is one) into the workspace."""
        rec, cap, pmap = self.library.figure(figure)
        pdf = cap['pdf_page']
        name = re.sub(r'[^A-Za-z0-9_-]+','-',cap['label']).strip('-') or 'figure'
        relative = f'media/book-{rec["id"]}-{name}.png'
        import pymupdf
        try:
            path = self.library.readable_path(rec)  # the library's own copy of a Drive book
            if path == rec['path'] and is_placeholder(os.stat(path)): raise OSError('not downloaded')  # never trigger a Drive download
            doc = pymupdf.open(path)  # read only; nothing is written next to the book
        except Exception:
            raise DomainError('BOOK','That book could not be opened just now.','Ask again in a moment.')
        with doc:
            if not 1 <= pdf <= doc.page_count:  # the file was replaced since it was mapped
                raise DomainError('BOOK','That book has changed since I last looked at it.','Ask again in a minute, once I have re-read it.')
            page = doc[pdf-1]; area = max(1,abs(page.rect.get_area()))
            rects = list({tuple(r):r for im in page.get_images(full=True) for r in page.get_image_rects(im[0]) if abs(r.get_area())/area>=.05}.values())
            rect = max(rects,key=lambda r:abs(r.get_area())) if rects else page.rect
            if rect.width*rect.height*zoom**2>20_000_000: raise DomainError('LIMIT','Raster exceeds 20 million pixels.','Reduce zoom.')
            with self.store.edit(workspace):
                path = self.store.path(workspace,relative); path.parent.mkdir(parents=True,exist_ok=True)
                page.get_pixmap(clip=rect,matrix=pymupdf.Matrix(zoom,zoom),alpha=False).save(path)
        return {'artifact':relative,'caption':cap['text'],'pdf_page':pdf,'printed':printed_page(pmap,pdf),'images':len(rects)}

    def measure_usage(self, workspace, transcript):
        # This diagnostic understands Claude Code only; never auto-search host histories.
        from cards import meter
        source=self.store.source(transcript)
        if source.suffix!='.jsonl': raise DomainError('TRANSCRIPT','Supply a Claude Code JSONL transcript.')
        for sub in source.with_suffix('').glob('subagents/agent-*.jsonl'):
            self.store.source(str(sub))
            self.store.source(str(sub.with_suffix('.meta.json')))
        with self.store.edit(workspace):
            prefix=f'usage/{uuid.uuid4().hex}'
            result=meter.run(SimpleNamespace(build=None,session=str(source),latest=None,out=str(self.store.path(workspace,prefix)),line=False))
        return {'format':'claude_code','summary':result.lines,'json':prefix+'/cost.json','markdown':prefix+'/cost.md'}


def _require_ocr():
    """Raise DEPENDENCY with the fix when the OCR engine that would run is not installed."""
    from cards.extract.ocr import backend
    doctor.require('ocria-nano' if backend()=='ocria-nano' else 'tesseract')


def _native_images(doc, page, number, area, min_frac, prefix, store, workspace):
    """A page's embedded images at their own resolution (what pdfimages does). None: fall back to rendering."""
    import io
    from PIL import Image
    out=[]; seen=set()
    for im in page.get_images(full=True):
        xref=im[0]
        if xref in seen: continue
        seen.add(xref)
        rects=[r for r in page.get_image_rects(xref) if abs(r.get_area())/area>=min_frac]
        if not rects: continue
        try:
            raw=doc.extract_image(xref)
            with Image.open(io.BytesIO(raw['image'])) as image:
                if image.width*image.height>20_000_000: raise DomainError('LIMIT','Embedded image exceeds 20 million pixels.')
                if raw.get('smask'):  # transparency lives in a separate mask image
                    mask=Image.open(io.BytesIO(doc.extract_image(raw['smask'])['image'])).convert('L')
                    rgba=image.convert('RGB'); flat=Image.new('RGB',rgba.size,'white')
                    flat.paste(rgba,mask=mask.resize(rgba.size)); image=flat
                relative=f'{prefix}/p{number:03d}_img{len(out)+1}.png'
                path=store.path(workspace,relative); path.parent.mkdir(parents=True,exist_ok=True)
                image.convert('RGB').save(path,'PNG')
                out.append({'artifact':relative,'slide':number,'width':image.width,'height':image.height,'native':True})
        except DomainError: raise
        except Exception:
            return None  # an encoding PIL can't read: render this page's placements instead
    return out
