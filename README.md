# popelyshyn.art

Source of the personal site [https://popelyshyn.art](https://popelyshyn.art).

## Deploy

Every push to `main` is auto-deployed to `https://popelyshyn.art` by Dokploy.

The `Dockerfile` builds an `nginx:alpine` image that serves the static files in
this repository on port **80**. Any HTML, CSS, JS, image or other static file
added to the repo (root or subfolders) is served as-is; there is no build step.

`index.html` is currently a placeholder until the real site is built.
