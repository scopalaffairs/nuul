#!/usr/bin/env python3
"""Explicit user-run Mac installation. Does not activate browser capture."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import sys


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--home',type=Path,default=Path.home())
    p.add_argument('--chatgpt-workspace',default='chatgpt-business-own')
    p.add_argument('--claude-workspace',default='claude-team-own')
    args = p.parse_args()
    home = args.home.resolve()
    root = home/'.local/share/nuul-sync'
    state = home/'.local/state/nuul-sync'
    if (root/'config.json').exists():
        raise SystemExit('Existing installation retained. Review its config before upgrading.')
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    state.mkdir(parents=True,exist_ok=True,mode=0o700)
    src = Path(__file__).resolve().parent
    repo = src.parent.parent
    shutil.copytree(repo/'api/scripts/nuul_sync',root/'scripts/nuul_sync',ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(src,root/'extension',ignore=shutil.ignore_patterns('*.test.cjs','install.py'))
    manifest = json.loads((src/'manifest.json').read_text())
    pub = base64.b64decode(manifest['key'])
    ext_id = ''.join(chr(97+int(c,16)) for c in hashlib.sha256(pub).hexdigest()[:32])
    origin = 'chrome-extension://'+ext_id+'/'
    config = {'extension_origin':origin,'state':str(state),
              'workspaces':{'chatgpt':args.chatgpt_workspace,'claude':args.claude_workspace}}
    (root/'config.json').write_text(json.dumps(config,indent=2)+'\n')
    (root/'config.json').chmod(0o600)
    wrapper = root/'native-host'
    wrapper.write_text('#!/bin/sh\nexport PYTHONPATH='+shlex.quote(str(root))+'\nexport NUUL_SYNC_CONFIG='+shlex.quote(str(root/'config.json'))+'\nexec '+shlex.quote(sys.executable)+' -m scripts.nuul_sync.native_host "$@" 2>>'+shlex.quote(str(state/'native-host.log'))+'\n')
    wrapper.chmod(0o700)
    # Brave on macOS looks up native hosts in Chrome's folder, not its own.
    native = home/'Library/Application Support/Google/Chrome/NativeMessagingHosts'
    native.mkdir(parents=True,exist_ok=True)
    host_manifest = native/'com.scopal.nuul_sync.json'
    if host_manifest.exists():
        raise SystemExit('Existing native host retained; installation needs manual reconciliation.')
    host_manifest.write_text(json.dumps({'name':'com.scopal.nuul_sync','description':'Private Nuul sync',
        'path':str(wrapper),'type':'stdio','allowed_origins':[origin]},indent=2)+'\n')
    host_manifest.chmod(0o600)
    agent = home/'Library/LaunchAgents/com.scopal.nuul-sync.plist'
    if agent.exists():
        raise SystemExit('Existing LaunchAgent retained; review it manually.')
    agent.parent.mkdir(parents=True,exist_ok=True)
    with agent.open('wb') as f:
        plistlib.dump({'Label':'com.scopal.nuul-sync','ProgramArguments':[sys.executable,'-m','scripts.nuul_sync.client','--state',str(state),'--home',str(home)],
                      'EnvironmentVariables':{'PYTHONPATH':str(root)},'StartInterval':900,'RunAtLoad':True,
                      'StandardOutPath':str(state/'sync.log'),'StandardErrorPath':str(state/'error.log')},f)
    agent.chmod(0o600)
    print(json.dumps({'extension_directory':str(root/'extension'),'extension_id':ext_id,
        'launch_agent':str(agent),'capture_enabled':False,'timer_loaded':False},indent=2))


if __name__ == '__main__':
    main()
