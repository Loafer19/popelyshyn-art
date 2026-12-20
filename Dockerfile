FROM nginx:alpine

# Serve the static visiting card. Repository notes never enter the image.
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY . /tmp/site
RUN rm -rf /tmp/site/.git /tmp/site/Dockerfile /tmp/site/.dockerignore \
        /tmp/site/nginx.conf /tmp/site/README.md /tmp/site/Agents.md /tmp/site/.claude \
    && cp -r /tmp/site/. /usr/share/nginx/html/ \
    && rm -rf /tmp/site

EXPOSE 80
