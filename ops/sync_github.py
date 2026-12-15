"""Build a complete, commit-pinned snapshot before replacing the searchable corpus."""
import hashlib
import json
import os
import re
from urllib.parse import quote

import httpx
from assistant_app.catalog import RECORDS, ROOT
from assistant_app.knowledge import inventory, replace_snapshot, search
from assistant_app.retrieval import encoder

OWNER = "Nihadk117"
MANIFESTS = {"package.json", "pyproject.toml", "requirements.txt", "cargo.toml"}
GITHUB = "https://api.github.com"

def pages(client, url):
    while url:
        result = client.get(url)
        result.raise_for_status()
        yield from result.json()
        url = result.links.get("next", {}).get("url")

def sections(text):
    heading = ""
    buf = []
    for line in (part for original in text.splitlines() for part in
                 ([original[i:i+1000] for i in range(0,len(original),1000)] or [""])):
        if line.startswith("#") or sum(map(len,buf))+len(line)>1000:
            if buf and (body:="\n".join(buf).strip()):
                yield heading,body
            buf = []
        if line.startswith("#"):
            heading = line.lstrip("# ").strip()[:120]
        else:
            buf.extend(line[i:i+1000] for i in range(0,len(line),1000))
    body="\n".join(buf).strip()
    if body:
        yield heading,body

def snapshot(client, raw):
    curated = {r["repo"].lower():r for r in RECORDS.values() if r.get("repo")}
    records = [r for r in RECORDS.values() if not r.get("repo")]
    approved = ROOT / "content/approved-profile.json"
    if approved.exists():
        for fact in json.loads(approved.read_text(encoding="utf8")):
            if not re.fullmatch(r"profile-[a-z0-9-]+",fact["id"]) or not fact["text"].strip():
                raise ValueError("Invalid approved profile section")
            records.append(dict(id=fact["id"],parent="profile",section="profile",
                                title=fact["title"],text=fact["text"],url="https://www.linkedin.com/in/nihad117/"))
    for repo in pages(client,f"{GITHUB}/users/{OWNER}/repos?per_page=100"):
        name = repo["name"]
        parent = dict(curated.get(name.lower(),{}))
        parent.update(id=parent.get("id","repo-"+name.lower()),title=parent.get("title",name),
                      text=parent.get("text") or repo["description"] or f"{name} is a public GitHub repository.",
                      repo=name,repoUrl=repo["html_url"],fork=repo["fork"],archived=repo["archived"],
                      section=parent.get("section","repository"),label=repo["language"] or "Repository")
        records.append(parent)
        if repo["size"]==0:
            continue
        base=f"{GITHUB}/repos/{OWNER}/{name}"
        commit=client.get(base+"/commits/"+quote(repo["default_branch"],safe="")).raise_for_status().json()
        revision=commit["sha"]
        tree=client.get(base+"/git/trees/"+commit["commit"]["tree"]["sha"]+"?recursive=1").raise_for_status().json()
        if tree.get("truncated"):
            raise RuntimeError(f"Incomplete file inventory for {name}")
        for entry in tree["tree"]:
            path=entry["path"]
            lower=path.lower()
            if entry["type"]!="blob" or entry.get("size",0)>240000 or any(x in lower.split("/") for x in ("vendor","node_modules","dist",".venv")):
                continue
            if lower not in MANIFESTS and lower not in {"readme","readme.md","readme.rst"} and not (lower.startswith("docs/") and lower.endswith(".md")):
                continue
            cache=ROOT/".cache"/"github-blobs"/entry["sha"]
            cache.parent.mkdir(parents=True,exist_ok=True)
            if cache.exists():
                data=cache.read_bytes()
            else:
                url=f"https://raw.githubusercontent.com/{OWNER}/{name}/{revision}/{quote(path)}"
                data=raw.get(url).raise_for_status().content
                if hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()!=entry["sha"]:
                    raise ValueError(f"Git blob mismatch: {name}/{path}")
                cache.write_bytes(data)
            for n,(heading,body) in enumerate(sections(data.decode("utf8",errors="replace"))):
                key=hashlib.sha256(f"{name}/{path}:{n}".encode()).hexdigest()[:20]
                records.append(dict(id="doc-"+key,parent=parent["id"],section="evidence",
                    title=f"{name} / {heading or path}",text=body[:1500],revision=revision,
                    url=f"{repo['html_url']}/blob/{revision}/{quote(path)}"))
    return records

def main():
    headers={"Accept":"application/vnd.github+json"}
    if token:=os.getenv("GITHUB_TOKEN"):
        headers["Authorization"]="Bearer "+token
    with httpx.Client(headers=headers,timeout=25) as client,httpx.Client(timeout=25) as raw:
        records=snapshot(client,raw)
    version=hashlib.sha256(json.dumps(records,sort_keys=True).encode()).hexdigest()[:16]
    if len(set(row["id"] for row in records)) != len(records):
        raise ValueError("Duplicate source ID")
    model = encoder()
    changed = replace_snapshot(records, model, version)
    actual = inventory()
    expected = {r["id"] for r in records if r.get("repo")}
    if {r["id"] for r in actual} != expected or any(r["snapshot"] != version for r in actual):
        raise RuntimeError("Published inventory does not match fetched repositories")
    evidence = search("Which database stores billing and inventory?", "repo-vk-automobiles", model)
    if not any("sqlite" in row["text"].lower() and row["snapshot"] == version for row in evidence):
        raise RuntimeError("Published snapshot failed the VK AutoMobiles evidence check")
    print(f"Published {len(records)} records, {changed} new or changed; snapshot {version}")
if __name__=="__main__":
    main()

