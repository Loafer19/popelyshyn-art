FROM nginx:alpine

# Serve the static visiting card. Repository notes never enter the image.
# The build refreshes the Braille row from public commits. If GitHub does not
# answer, the script keeps the row already saved in index.html.
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY . /tmp/site
RUN apk add --no-cache --virtual .braille python3 tzdata \
    && python3 /tmp/site/scripts/collect_braille.py --html /tmp/site/index.html \
    && apk del .braille \
    && rm -rf /tmp/site/.git /tmp/site/Dockerfile /tmp/site/.dockerignore \
        /tmp/site/nginx.conf /tmp/site/README.md /tmp/site/Agents.md \
        /tmp/site/.claude /tmp/site/scripts \
    && cp -r /tmp/site/. /usr/share/nginx/html/ \
    && rm -rf /tmp/site

EXPOSE 80
