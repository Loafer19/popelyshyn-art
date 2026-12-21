# popelyshyn.art

Source of the personal site [https://popelyshyn.art](https://popelyshyn.art).

## Deploy

Every push to `main` is auto-deployed to `https://popelyshyn.art` by Dokploy.

The `Dockerfile` builds an `nginx:alpine` image that serves the static visiting
card on port **80**. While that image builds, `scripts/collect_braille.py`
refreshes the Braille row in `index.html` from public commits in the
repositories the page already links to. Days follow the Europe/Kyiv calendar.
If GitHub does not answer, the build keeps the row already saved in
`index.html` and does not invent dots. Python is removed before the image is
finished, so the running container is still nginx.

`index.html` is the public page. `README.md` stays in the Git repository and is
not copied into the image. Nginx also returns 404 for Markdown files, so this
file is not a public page.
