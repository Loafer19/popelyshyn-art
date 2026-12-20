# popelyshyn.art

Source of the personal site [https://popelyshyn.art](https://popelyshyn.art).

## Deploy

Every push to `main` is auto-deployed to `https://popelyshyn.art` by Dokploy.

The `Dockerfile` builds an `nginx:alpine` image that serves the static visiting
card on port **80**. There is no JavaScript build.

`index.html` is the public page. `README.md` stays in the Git repository and is
not copied into the image. Nginx also returns 404 for Markdown files, so this
file is not a public page.
