FROM python:3.12-slim
WORKDIR /project
COPY site /project/site
ARG SITE_ORIGIN
ARG SITE_EMAIL
ARG STUDIO_ORIGIN=""
ARG SEARCH_VERIFICATION=""
RUN python site/build.py --origin "$SITE_ORIGIN" --email "$SITE_EMAIL" --studio "$STUDIO_ORIGIN" --verification "$SEARCH_VERIFICATION"
FROM python:3.12-slim
WORKDIR /project/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m polygen && mkdir /data && chown polygen /data
COPY backend/app ./app
COPY --from=0 /project/site/dist /project/site/dist
ENV POLYGEN_DATABASE_PATH=/data/public.db POLYGEN_STORAGE_DIR=/data/storage PYTHONDONTWRITEBYTECODE=1
USER 10001
EXPOSE 8080
CMD ["python","-m","uvicorn","app.public_site:app","--host","0.0.0.0","--port","8080","--proxy-headers","--forwarded-allow-ips","172.29.77.2"]
