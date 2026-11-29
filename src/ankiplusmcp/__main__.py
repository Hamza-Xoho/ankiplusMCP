"""Entry point: serve the MCP over stdio (default), or run doctor/setup. No global configuration writes."""
import argparse
import importlib.metadata
import logging
import os
from pathlib import Path
import sys
from . import settings

COMMANDS = ('serve', 'doctor', 'setup', 'update', 'library-worker')


def serve(argv):
    from .service import Service
    from .server import create_server
    from . import updates
    parser=argparse.ArgumentParser(prog='ankiplusmcp serve',description='AnkiPlus mechanical helper MCP (stdio). Configure the official Anki MCP separately in the host.')
    parser.add_argument('--workspace-root',default=os.environ.get('ANKIPLUS_WORKSPACE_ROOT') or str(settings.default_workspace_root()))
    parser.add_argument('--source-root',action='extend',nargs='+',default=None,help='Allowed readable source directory; give several after one flag or repeat the flag. Otherwise ANKIPLUS_SOURCE_ROOTS, then folders the client offers, then a safe working directory.')
    parser.add_argument('--profile',default=None,help='Built-in profile: '+', '.join(sorted(settings.PROFILES))+'. Overrides the config file.')
    parser.add_argument('--config',default=None,help='Config TOML with profile, note_type, tag_root, browser. Defaults to ANKIPLUS_CONFIG, then the per-user config directory.')
    parser.add_argument('--browser',default=None,help='Browser for card previews: auto (default), chromium, chrome, or the absolute path of a browser program. Overrides the config file.')
    parser.add_argument('--books',action='extend',nargs='*',default=None,help='Read-only textbook folder; also readable as a source. Otherwise ANKIPLUS_BOOKS_FOLDERS.')
    parser.add_argument('--library-root',default=os.environ.get(settings.LIBRARY_ROOT_ENV) or str(settings.default_library_root()),help='Where the textbook library keeps its index.')
    args=parser.parse_args(argv)
    config=Path(args.config) if args.config else None
    try:
        profile=settings.load_profile(args.profile,config,os.environ)
        browser=settings.load_browser(args.browser,config,os.environ)
    except ValueError as exc: parser.error(str(exc))
    logging.basicConfig(level=logging.WARNING)
    books=settings.configured_books_folders(args.books,os.environ)
    service=Service(args.workspace_root,None,profile,browser,books_folders=books,library_root=Path(args.library_root))
    configured=settings.configured_source_roots(args.source_root,os.environ)
    if configured: service.store.set_source_roots(*configured)
    _start_library_helper(service)
    try: create_server(service,update_notice=updates.startup(os.environ)).run(transport='stdio')
    finally: service.close()
    return 0


def _start_library_helper(service, home=None):
    """Keep an installed overnight helper's launcher current; without one, read books while the server runs."""
    from .library import helper
    library=service.library
    try: helper.refresh_script(library.root,sys.executable,home=home)
    except Exception: logging.getLogger(__name__).warning('could not refresh the overnight helper',exc_info=True)
    installed=bool((library.catalog.load().get('helper') or {}).get('installed'))
    if not installed and library.folders and not library.summary()['setup_needed']:
        library.start_background()


def main(argv=None):
    """`serve` is the default, so a bare flag list keeps meaning what it always did."""
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv[:1]==['--version']:
        print('ankiplusmcp '+importlib.metadata.version('ankiplusmcp'))
        return 0
    command=argv.pop(0) if argv and argv[0] in COMMANDS else 'serve'
    settings.extend_tool_path(os.environ)
    if command=='serve': return serve(argv)
    if command=='library-worker':
        from .library import helper
        return helper.worker_main(argv)
    if command=='update':
        from . import updates
        return updates.update_main(argv)
    from . import doctor
    return doctor.doctor_main(argv) if command=='doctor' else doctor.setup_main(argv)


if __name__=='__main__': sys.exit(main())
