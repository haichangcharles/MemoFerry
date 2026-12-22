# MemoFerry project site

Serve this directory as static files. No build step, backend, API key or package manager is required. From the repository root run

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory website
```

Open [English](http://127.0.0.1:8000/) or [简体中文](http://127.0.0.1:8000/?lang=zh). The history example switches between two illustrative outputs in the browser. The SDK test runs the corresponding Python on both revisions.

Deploy only `index.html`, `style.css`, `app.js`, `mark.svg`, `wordmark.svg`, `ferry.svg` and the complete `fonts/` directory. Keep relative asset paths intact for subdirectory hosting. This site does not serve Studio or request access to local memory. Never point the public site at a private gateway.

## Typography

[IBM Plex](https://github.com/IBM/plex/tree/73100777cf169aeaf7a71a2648dbc936d1defbaf/packages) supplies the original Latin1 WOFF2 files for Sans (Regular, Medium and SemiBold) and Mono (Regular). The site serves fonts locally. Include [the SIL Open Font License](fonts/OFL.txt) with the fonts. Chinese text uses platform fonts.

The English headings use [Jost Regular](fonts/OFL-jost.txt). The [wordmark](wordmark.svg) uses outlines from [Fraunces Bold Italic](fonts/OFL-fraunces.txt) with adjusted spacing and a custom pennant above the F. The lettering is stored as an SVG, so it does not require a separate font request.
