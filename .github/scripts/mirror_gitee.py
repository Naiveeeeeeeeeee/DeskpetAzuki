"""Publish verified GitHub release files to the owner's public Gitee download mirror."""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

API = "https://gitee.com/api/v5"
PROJECT = "DeskpetAzuki"
MARKER = "小豆泥桌宠官方备用下载 · github.com/Naiveeeeeeeeeee/DeskpetAzuki"
FILES = {"Windows": "Douni-windows-x64.zip", "Mac": "Douni-macos-arm64.zip", "Linux": "Douni-linux-x64.zip"}
MANIFEST = "Douni-update.txt"
KEY = Path(__file__).with_name("douni-release-public.pem")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(path, *, token=None, method="GET", fields=None, upload=None):
    headers = {"Accept": "application/json"}
    data = None
    if token:
        headers["Authorization"] = "Bearer " + token
    if upload:
        name, content = upload
        boundary = uuid.uuid4().hex
        headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
        data = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode() + content + f'\r\n--{boundary}--\r\n'.encode()
    elif fields:
        data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    with urllib.request.build_opener(NoRedirect).open(req, timeout=180) as response:
        return json.load(response)


def verify(tag, directory):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("需要三端完整发行版的版本标签")
    manifest = (directory / MANIFEST).read_bytes()
    lines = manifest.decode().splitlines()
    if not lines or lines[0] != "Douni mirror v1":
        raise ValueError("发行清单格式错误")
    files = {}
    for line in lines[1:]:
        message, signature = line.rsplit(" ", 1)
        fmt, version, platform, size, digest = message.split(" ")
        if fmt != "Douni1" or "v" + version != tag or platform not in FILES or FILES[platform] in files:
            raise ValueError("清单版本或平台错误")
        with tempfile.NamedTemporaryFile() as sig:
            sig.write(base64.b64decode(signature, validate=True))
            sig.flush()
            subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(KEY), "-signature", sig.name],
                           input=message.encode(), check=True)
        name = FILES[platform]
        data = (directory / name).read_bytes()
        if len(data) != int(size) or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{name} 与已签名的清单不符")
        files[name] = data
    if set(files) != set(FILES.values()):
        raise ValueError("缺少平台安装包")
    files[MANIFEST] = manifest
    return files


def pages(path, token=None):
    for index in range(1, 1001):
        rows = request(f"{path}?page={index}&per_page=100", token=token)
        yield from rows
        if len(rows) < 100:
            return
    raise RuntimeError("分页未结束")


def mirror(tag, files, token):
    owner = request("/user", token=token)["login"]
    path = "/repos/" + urllib.parse.quote(owner, safe="") + "/" + PROJECT
    try:
        repo = request(path, token=token)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        repo = request("/user/repos", token=token, method="POST",
                       fields={"name": PROJECT, "private": "false", "auto_init": "true", "description": MARKER})
    if repo.get("private") is not False or repo["owner"]["login"].casefold() != owner.casefold():
        raise RuntimeError("同名仓库的归属或公开状态不符")
    path = "/repos/" + "/".join(urllib.parse.quote(s, safe="") for s in repo["full_name"].split("/"))
    public = request(path)
    if public["id"] != repo["id"] or public.get("private") is not False:
        raise RuntimeError("Gitee 仓库未通过匿名读取")
    releases = path + "/releases"
    stage = "Douni staging v1"
    manifest = files[MANIFEST].decode().strip()
    release = next((r for r in pages(releases, token) if r["tag_name"] == tag), None)
    if release is None:
        release = request(releases, token=token, method="POST",
                          fields={"tag_name": tag, "target_commitish": repo["default_branch"],
                                  "name": "小豆泥 " + tag, "body": stage, "prerelease": "true"})
    release_path = releases + "/" + str(release["id"])
    if release["body"].replace("\r", "").strip() not in (stage, manifest):
        raise RuntimeError("同名发行版已有其他内容")
    attachments = release_path + "/attach_files"
    existing = {a["name"] for a in pages(attachments, token)}
    for name, data in files.items():
        if name not in existing:
            request(attachments, token=token, method="POST", upload=(name, data))
    published_files = {a["name"]: a for a in pages(attachments)}
    for name, data in files.items():
        address = published_files[name]["browser_download_url"]
        if urllib.parse.urlsplit(address).netloc != "gitee.com" or not address.startswith("https://"):
            raise ValueError("附件入口不在 Gitee")
        with urllib.request.urlopen(address, timeout=180) as response:
            host = (urllib.parse.urlsplit(response.url).hostname or "").lower()
            if host.endswith((".githubusercontent.com", ".github.com")) or host == "github.com":
                raise ValueError("附件仍依赖 GitHub")
            if response.read(len(data) + 1) != data:
                raise ValueError(f"{name} 匿名下载内容不一致")
    request(release_path, token=token, method="PATCH",
            fields={"tag_name": tag, "name": "小豆泥 " + tag, "body": manifest, "prerelease": "false"})
    live = next(r for r in pages(releases) if r["id"] == release["id"])
    if live.get("prerelease") or live.get("draft") or live["body"].replace("\r", "").strip() != manifest:
        raise RuntimeError("公开发行清单未生效")
    print(repo["html_url"] + "/releases/tag/" + tag)


if __name__ == "__main__":
    version_tag, folder = sys.argv[1:]
    packages = verify(version_tag, Path(folder))
    if token := os.environ.get("GITEE_TOKEN"):
        mirror(version_tag, packages, token)
    else:
        sys.exit("安装包签名验证通过。发布还需要仓库 Actions secret GITEE_TOKEN。")
