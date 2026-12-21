# MemoFerry project site

Serve this directory as static files. No build step, backend, API key or package manager is required. From the repository root run

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory website
```

Open [English](http://127.0.0.1:8000/) or [简体中文](http://127.0.0.1:8000/?lang=zh). The history example switches between two illustrative outputs in the browser. The SDK test runs the corresponding Python on both revisions.

Deploy only `index.html`, `style.css`, `app.js`, `mark.svg` and `ferry.svg`. Keep relative asset paths intact for subdirectory hosting. This site does not serve Studio or request access to local memory. Never point the public site at a private gateway.
