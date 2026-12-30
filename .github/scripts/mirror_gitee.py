"""Publish signed DeskpetAzuki releases to Gitee and reclaim old release storage."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPO = 'Naiveeeeeeeeee/deskpetazuki'
GITHUB_REPO = 'Naiveeeeeeeeeee/DeskpetAzuki'
KEY = Path.home() / 'Library/Application Support/AzukiDesk/Signing/release-key'
DOWNLOAD_KEY = Path.home() / 'Library/Application Support/AzukiDesk/DownloadReleaseSigning/release-key'
PUBLIC = Path(__file__).with_name('release-public.pem')
if not PUBLIC.is_file():
    PUBLIC = PUBLIC.with_name('douni-release-public.pem')
NAMES = {
    'Windows': 'Douni-windows-x64.zip',
    'Mac': 'Douni-macos-arm64.zip',
    'Linux': 'Douni-linux-x64.zip',
}
LOCAL = {
    'Windows': '小豆泥_Windows.zip',
    'Mac': '小豆泥_Mac_M系列.zip',
    'Linux': '小豆泥_Linux_x64.zip',
}
MANIFEST = 'Douni-update.txt'
MARK = 'Douni mirror v1'
DOWNLOAD_MARK = 'Douni mirror v2'
DOWNLOAD_PUBLIC = Path(__file__).with_name('douni-release-download-public.pem')
GITHUB_SUFFIXES = {'Windows': '-windows', 'Mac': '-macos-download', 'Linux': '-linux'}
STAGING = 'Douni staging v1'
LIMIT = 1_000_000_000
FILE_LIMIT = 100_000_000


def number(tag):
    if not re.fullmatch(r'v?[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}', tag):
        raise ValueError('无效版本号')
    return tuple(map(int, tag.removeprefix('v').split('.')))


def sign(version, files, download=False):
    lines = [DOWNLOAD_MARK if download else MARK]
    key = DOWNLOAD_KEY if download else KEY
    format_name = 'Douni2' if download else 'Douni1'
    for platform, name in NAMES.items():
        data = files[name]
        message = f'{format_name} {version} {platform} {len(data)} {hashlib.sha256(data).hexdigest()}'
        signature = subprocess.check_output([key, 'sign'], input=message.encode())
        lines.append(message + ' ' + base64.b64encode(signature).decode())
    return '\n'.join(lines) + '\n'


def records(body, version):
    lines = (body or '').splitlines()
    if not lines or lines[0] not in (MARK, DOWNLOAD_MARK) or (len(lines)!=4 and not (len(lines)==2 and lines[0]==MARK and lines[1].split()[2:3]==["Mac"])):
        return {}
    download = lines[0] == DOWNLOAD_MARK
    key = DOWNLOAD_PUBLIC if download else PUBLIC
    expected_marker = 'Douni2' if download else 'Douni1'
    found = {}
    for line in lines[1:]:
        fields = line.split(' ')
        if len(fields) != 6:
            return {}
        marker, signed_version, platform, size, digest, signature = fields
        if (marker != expected_marker or signed_version != version or platform not in NAMES
                or NAMES[platform] in found or not re.fullmatch(r'[1-9][0-9]{0,8}', size)
                or not re.fullmatch(r'[a-f0-9]{64}', digest)):
            return {}
        try:
            decoded = base64.b64decode(signature, validate=True)
        except binascii.Error:
            return {}
        with tempfile.NamedTemporaryFile() as proof:
            proof.write(decoded)
            proof.flush()
            checked = subprocess.run(
                ['openssl', 'dgst', '-sha256', '-verify', key, '-signature', proof.name],
                input=' '.join(fields[:-1]).encode(), capture_output=True,
            )
        if checked.returncode:
            return {}
        found[NAMES[platform]] = (int(size), digest)
    return found


def load_files(directory, version, published, sign_download=False):
    files = {}
    for platform, name in NAMES.items():
        local = directory / LOCAL[platform]
        path = local if not published and local.exists() else directory / name
        if published and path.stat().st_size > FILE_LIMIT:
            raise ValueError(f'{name} 超出 Gitee 单附件 100 MB 限制')
        with zipfile.ZipFile(path) as archive:
            stamps = [item for item in archive.namelist() if item.split('/')[-1] == 'douni-release.version']
            if len(stamps) != 1 or archive.read(stamps[0]).decode().strip() != version:
                raise ValueError(f'{name} 内的版本号与 {version} 不一致')
        files[name] = path.read_bytes()
    signed = directory / MANIFEST
    if published:
        manifest = signed.read_bytes()
    else:
        manifest = sign(version, files, download=sign_download).encode()
    expected = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in files.items()}
    if records(manifest.decode(), version) != expected:
        raise ValueError('三端安装包与发行签名不匹配')
    if not published:
        signed.write_bytes(manifest)
    return files, manifest


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class QuotaBlocked(RuntimeError):
    pass


class UploadInterrupted(RuntimeError):
    pass


class Gitee:
    def __init__(self, token=None):
        self.base = 'https://gitee.com/api/v5/repos/' + REPO
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect)

    def request(self, path, method='GET', fields=None, file=None):
        if file:
            return self.upload(path, file)
        body = None
        headers = {}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        if fields is not None:
            body = urllib.parse.urlencode(fields).encode()
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
        req = urllib.request.Request(self.base + path, data=body, headers=headers, method=method)
        # A temporary gateway failure while listing one old release should
        # not restart the inventory. Never replay a write automatically.
        delays = (2, 5, 12, 25, 45)
        for attempt in range(len(delays) + 1):
            try:
                with self.opener.open(req, timeout=60) as response:
                    raw = response.read()
                break
            except urllib.error.HTTPError as error:
                if method != 'GET' or error.code not in (502, 503, 504) or attempt == len(delays):
                    raise RuntimeError(f'Gitee {method} {path} 失败（HTTP {error.code}）') from None
                error.close()
                print(f'Gitee 查询遇到 HTTP {error.code}，{delays[attempt]} 秒后重试', flush=True)
                time.sleep(delays[attempt])
        return json.loads(raw) if raw.strip() else None

    def upload(self, path, file):
        name, data = file
        if not self.token or not re.fullmatch(r'[A-Za-z0-9._~+/=-]+', self.token):
            raise RuntimeError('Gitee 发行任务缺少有效的写入凭据')
        limit = getattr(self, "upload_seconds", 1200) if len(data) >= 8 * 1024 * 1024 else 420
        # Curl streams the multipart payload and keeps the token out of command arguments.
        with tempfile.TemporaryDirectory(prefix='douni-upload-') as folder:
            package = Path(folder) / name
            response = Path(folder) / 'response'
            package.write_bytes(data)
            config = f'header = "Authorization: Bearer {self.token}"\n'
            try:
                result = subprocess.run(
                    ['curl', '--config', '-', '--http1.1', '--proto', '=https',
                     '--connect-timeout', '12', '--max-time', str(limit), '--speed-time', '150',
                     '--speed-limit', '512', '--silent', '--show-error', '-H', 'Expect:',
                     '--form', f'file=@{package};type=application/octet-stream',
                     '--output', str(response), '--write-out', '%{http_code}', self.base + path],
                    input=config, text=True, capture_output=True, timeout=limit+15,
                )
            except subprocess.TimeoutExpired:
                raise UploadInterrupted(f'{name} 上传超时') from None
            if result.returncode:
                raise UploadInterrupted(f'{name} 上传断开（curl {result.returncode}）')
            code = int(result.stdout.strip())
            raw = response.read_bytes()
            if 200 <= code < 300:
                return json.loads(raw) if raw.strip() else None
            message = raw[:4096].decode(errors='replace')
            if re.search(r'容量不足|总容量|空间不足|容量上限|附件容量|quota exceeded|storage limit|storage quota',
                         message, re.I):
                raise OverflowError('Gitee 附件总容量不足')
            if code in {408, 425, 429, 500, 502, 503, 504}:
                raise UploadInterrupted(f'{name} 上传暂时不可用（HTTP {code}）')
            raise RuntimeError(f'Gitee 上传 {name} 失败（HTTP {code}）')

    def pages(self, path):
        for page in range(1, 1001):
            rows = self.request(f'{path}?page={page}&per_page=100')
            yield from rows
            if len(rows) < 100:
                return
        raise RuntimeError('Gitee 发行版分页超过限制')

    def inventory(self):
        total = 0
        managed = []
        for release in self.pages('/releases'):
            path = f'/releases/{release["id"]}/attach_files'
            items = list(self.pages(path))
            total += sum(item['size'] for item in items)
            tag = release['tag_name']
            if not re.fullmatch(r'v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}', tag):
                continue
            signed = records(release.get('body'), tag[1:])
            own = {item['name']: item for item in items
                   if item['name'] in signed and item['size'] == signed[item['name']][0]}
            if own:
                for name, item in own.items():
                    own[name] = dict(item, signed_digest=signed[name][1])
                managed.append((number(tag), path, own, set(own) == set(NAMES.values())))
        return total, managed


def rotation(managed, incoming):
    keep = max((v for v, _, _, complete in managed if complete and v < incoming), default=None)
    for version, path, files, _ in sorted(managed):
        if version < incoming and version != keep:
            yield path, list(files.values())


def verify_download(item, digest, size):
    url = urllib.parse.urlsplit(item['browser_download_url'])
    if url.scheme != 'https' or url.netloc != 'gitee.com':
        raise RuntimeError('Gitee 附件地址异常')
    with tempfile.TemporaryDirectory(prefix='douni-download-') as folder:
        package = Path(folder) / 'asset'
        # Retry a fresh unauthenticated request when the public CDN resets a connection.
        result = subprocess.run(
            ['curl', '--fail', '--silent', '--show-error', '--location', '--max-redirs', '5',
             '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '10',
             '--max-time', '300', '--retry', '3', '--retry-all-errors', '--retry-max-time', '330',
             '--max-filesize', str(size), '--output', str(package), '--write-out', '%{url_effective}',
             url.geturl()],
            capture_output=True, text=True, timeout=645,
        )
        if result.returncode:
            raise RuntimeError(f'{item["name"]} 的匿名下载失败（curl {result.returncode}）')
        host = urllib.parse.urlsplit(result.stdout).hostname or ''
        if host == 'github.com' or host.endswith(('.github.com', '.githubusercontent.com')):
            raise RuntimeError('Gitee 附件重定向到了 GitHub')
        with package.open('rb') as downloaded:
            valid = package.stat().st_size == size and hashlib.file_digest(downloaded, 'sha256').hexdigest() == digest
        if not valid:
            raise RuntimeError(f'{item["name"]} 的匿名下载与原包不一致')


def verify_github_release(tag, files):
    url = f'https://api.github.com/repos/{GITHUB_REPO}/releases/tags/{tag}'
    headers = {
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'DeskpetAzuki-Gitee-Mirror',
    }
    token = os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            release = json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'GitHub 未能确认 {tag} 已公开发布（HTTP {error.code}）') from None
    if (release.get('tag_name') != tag or release.get('draft') is not False
            or release.get('prerelease') is not False or not release.get('published_at')):
        raise RuntimeError(f'GitHub {tag} 尚未正式发布')
    assets = {asset['name']: asset for asset in release.get('assets', [])}
    for name, data in files.items():
        asset = assets.get(name, {})
        digest = 'sha256:' + hashlib.sha256(data).hexdigest()
        if (asset.get('state') != 'uploaded' or asset.get('size') != len(data)
                or asset.get('digest') != digest):
            raise RuntimeError(f'GitHub {tag} 的正式附件 {name} 尚未完整上传或校验值不符')


def verify_split_release(tag, release_files):
    for platform, name in NAMES.items():
        assets = {name: release_files[name]}
        if platform == 'Mac':
            assets[MANIFEST] = release_files[MANIFEST]
        verify_github_release(tag + GITHUB_SUFFIXES[platform], assets)


def verified_release_record(api, tag, body):
    release = api.request('/releases/tags/' + tag)
    if release['tag_name'] != tag or release.get('prerelease') or release.get('draft'):
        raise RuntimeError(f'Gitee {tag} 尚未正式发布')
    if (release.get('body') or '').splitlines() != body.splitlines():
        raise RuntimeError(f'Gitee {tag} 的发行签名不一致')
    return release


def verify_release(api, tag, files, body):
    release = verified_release_record(api, tag, body)
    assets = {item['name']: item for item in release.get('assets', [])}
    for name, data in files.items():
        if name not in assets:
            raise RuntimeError(f'Gitee 发行版缺少 {name}')
        verify_download(assets[name], hashlib.sha256(data).hexdigest(), len(data))
        print('匿名下载验证通过', name, flush=True)


def publish(api, version, files, manifest, commit):
    tag = 'v' + version
    body = manifest.decode()
    files = dict(files, **{MANIFEST: manifest})
    release = next((row for row in api.pages('/releases') if row['tag_name'] == tag), None)
    if release and not release.get('prerelease'):
        public = Gitee()
        published = verified_release_record(public, tag, body)
        if published['id'] != release['id']:
            raise RuntimeError(f'Gitee {tag} 的公开发行 ID 不一致')
        if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
            verify_release(public, tag, files, body)
            return
        # Re-running a public release checks write access without changing its content.
        path = f'/releases/{published["id"]}'
        unchanged = dict(tag_name=tag, name=published['name'], body=published['body'], prerelease='false')
        api.request(path, 'PATCH', unchanged)
        actual = verified_release_record(public, tag, body)
        if actual['name'] != published['name']:
            raise RuntimeError(f'Gitee {tag} 的发行版标题与原版不一致')
        print('Gitee 发行版写入权限验证通过', tag, flush=True)
        verify_release(public, tag, files, body)
        return
    if release and release.get('body') != STAGING:
        raise RuntimeError('同名预发行版不属于自动发布流程')
    total, managed = api.inventory()
    old = iter(rotation(managed, number(tag)))

    def prune():
        nonlocal total
        batch = next(old, None)
        if batch is None:
            raise QuotaBlocked('Gitee 额度不足，没有可清理的旧安装包，已保留上一完整版本')
        path, items = batch
        for item in items:
            try:
                verify_download(item, item['signed_digest'], item['size'])
            except (RuntimeError, urllib.error.URLError, TimeoutError, subprocess.TimeoutExpired) as error:
                print('保留未能验证的旧包', item['name'], str(error))
                continue
            api.request(f'{path}/{item["id"]}', 'DELETE')
            total -= item['size']
            print('已清理旧安装包', path, item['name'])

    if release is None:
        release = api.request('/releases', 'POST', dict(
            tag_name=tag, target_commitish=commit, name='小豆泥 ' + tag, body=STAGING, prerelease='true',
        ))
    path = f'/releases/{release["id"]}'
    attachments = path + '/attach_files'
    current = {item['name']: item for item in api.pages(attachments)}
    missing = sum(len(data) for name, data in files.items() if name not in current)
    while total + missing > LIMIT:
        prune()

    # Slow links can take over 20 minutes per release ZIP. Upload independent
    # files together. Only the coordinator can reclaim storage or promote.
    def transfer(name, data):
        def lookup():
            return next((v for v in api.pages(attachments) if v['name'] == name), None)

        item = lookup()
        if item is None:
            print('正在上传 Gitee 附件', name, flush=True)
            api.request(attachments, 'POST', file=(name, data))
            item = lookup()
            if item is None:
                raise UploadInterrupted('等待附件可见')
        if item['size'] != len(data):
            raise RuntimeError('同名附件大小不匹配，保留并等待核查')
        verify_download(item, hashlib.sha256(data).hexdigest(), len(data))

    pending = dict(files)
    # Fit both attempts and verification within the 180 minute job limit.
    # Small files go first so even the slowest runner can resume with both
    # large archives in flight. Recheck existing uploads before every POST.
    for attempt, seconds in enumerate((3600, 4200), 1):
        api.upload_seconds = seconds
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {}
            # Two uploads may report the same storage limit. Retry both
            # after the first reclamation before discarding another release.
            generation = 0
            for name in sorted(pending, key=lambda key: len(pending[key])):
                if len(pending[name]) >= 8 * 1024 * 1024:
                    jobs[pool.submit(transfer, name, pending[name])] = (name, generation)
                    continue
                try:
                    while True:
                        try:
                            transfer(name, pending[name])
                            break
                        except OverflowError:
                            prune()
                    del pending[name]
                except QuotaBlocked:
                    raise
                except (RuntimeError, OSError, urllib.error.URLError, subprocess.TimeoutExpired) as exc:
                    print(name, '第', attempt, '轮未通过', type(exc).__name__, flush=True)
            while jobs:
                job = next(as_completed(jobs))
                name, started = jobs.pop(job)
                try:
                    job.result()
                    del pending[name]
                except OverflowError:
                    if started == generation:
                        prune()
                        generation += 1
                    jobs[pool.submit(transfer, name, pending[name])] = (name, generation)
                except (RuntimeError, OSError, urllib.error.URLError, subprocess.TimeoutExpired) as exc:
                    print(name, '第', attempt, '轮未通过', type(exc).__name__, flush=True)
        if not pending:
            break
        if attempt == 1:
            time.sleep(15)
    if pending:
        raise RuntimeError('保留预发行，等待续传或核查 ' + ', '.join(pending))
    api.request(path, 'PATCH', dict(tag_name=tag, body=body, prerelease='false', name='小豆泥 ' + tag))
    verify_release(Gitee(), tag, files, body)
    print('已发布', 'https://gitee.com/' + REPO + '/releases/tag/' + tag)


def sync_tag(version, token, split=False, legacy_mac=False):
    tag_ref = 'refs/tags/v' + version
    source_ref = tag_ref + ('-macos' if legacy_mac else GITHUB_SUFFIXES['Mac'] if split else '')
    github = 'https://github.com/' + GITHUB_REPO + '.git'
    gitee = 'https://gitee.com/' + REPO + '.git'
    with tempfile.TemporaryDirectory(prefix='douni-mirror-') as folder:
        def git(*args, **kwargs):
            return subprocess.check_output(
                ['git', '-c', 'credential.helper=', '-C', folder, *args], text=True, **kwargs,
            ).strip()

        git('init', '--quiet')
        source = {}
        for line in git('ls-remote', github, source_ref, source_ref + '^{}').splitlines():
            sha, ref = line.split()
            source[ref] = sha
        expected = source.get(source_ref)
        if not expected:
            raise RuntimeError(f'GitHub 未找到 {source_ref}')
        commit = source.get(source_ref + '^{}', expected)
        remote = git('ls-remote', '--refs', gitee, tag_ref)
        if remote and remote.split()[0] != expected:
            raise RuntimeError(f'Gitee 的 {tag_ref} 指向其他提交')
        fetch_depth = ('--depth=1',) if remote else ()
        git('fetch', '--no-tags', *fetch_depth, github, f'{source_ref}:{tag_ref}')
        if git('rev-parse', tag_ref) != expected:
            raise RuntimeError(f'同步期间 GitHub 的 {tag_ref} 发生变化')
        askpass = Path(folder) / 'askpass'
        askpass.write_text('#!/bin/sh\ncase "$1" in\n *Username*) printf "%s\\n" "$GITEE_USER";;\n *) printf "%s\\n" "$GITEE_TOKEN";;\nesac\n')
        askpass.chmod(0o700)
        environment = dict(os.environ, GIT_ASKPASS=str(askpass), GIT_TERMINAL_PROMPT='0',
                           GITEE_USER=REPO.split('/')[0], GITEE_TOKEN=token, LC_ALL='C')
        push_mode = ('--dry-run',) if remote else ()
        git('-c', 'http.followRedirects=false', 'push', *push_mode, gitee, f'{tag_ref}:{tag_ref}', env=environment)
        checked = git('ls-remote', '--refs', gitee, tag_ref)
        if not checked or checked.split()[0] != expected:
            raise RuntimeError(f'Gitee 未同步 {tag_ref}')
        if remote:
            print('Gitee Git 推送权限验证通过，已有标签保持不变', tag_ref, flush=True)
        return commit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    parser.add_argument('directory', type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--mirror', action='store_true', help='同步 GitHub 正式发行包和版本标签')
    modes.add_argument('--verify-mirror', action='store_true', help='匿名核查 Gitee 正式发行包')
    modes.add_argument('--sign-download', action='store_true', help='使用新下载渠道密钥签署三端清单')
    modes.add_argument('--mirror-split', action='store_true', help='合并三个 GitHub 平台正式发行到 Gitee')
    modes.add_argument('--verify-split', action='store_true', help='匿名核查由平台标签合并的 Gitee 正式发行')
    args = parser.parse_args()
    # The existing GitHub Actions entry point passes a v-prefixed release tag.
    version = args.version.removeprefix('v')
    number(args.version)
    split = args.mirror_split or args.verify_split
    mirror = args.mirror or args.mirror_split
    verify = args.verify_mirror or args.verify_split
    if not (split or mirror or verify or args.sign_download):
        mirror = args.version.startswith('v')
    files, manifest = load_files(args.directory, version, mirror or verify, args.sign_download)
    tag = 'v' + version
    if split and not manifest.decode().startswith(DOWNLOAD_MARK + '\n'):
        raise RuntimeError('分平台发行缺少新下载渠道签名')
    if verify or mirror:
        release_files = dict(files, **{MANIFEST: manifest})
        (verify_split_release if split else verify_github_release)(tag, release_files)
    if verify:
        verify_release(Gitee(), tag, release_files, manifest.decode())
    elif mirror:
        token = os.environ.get('GITEE_TOKEN')
        if not token:
            parser.error('GITEE_TOKEN 未配置，不能写入 Gitee')
        commit = sync_tag(version, token, split)
        publish(Gitee(token), version, files, manifest, commit)


if __name__ == '__main__':
    main()
