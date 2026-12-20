FROM nginx:alpine

# Serve every static file in the repo root and subfolders (except Docker/repo metadata).
COPY . /tmp/site
RUN rm -rf /tmp/site/.git /tmp/site/Dockerfile /tmp/site/.dockerignore \
    && cp -r /tmp/site/. /usr/share/nginx/html/ \
    && rm -rf /tmp/site

EXPOSE 80
