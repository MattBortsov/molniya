FROM python:3.12-alpine

ENV MOLNIYA_PAY_PDF_FONT=/usr/share/fonts/dejavu/DejaVuSans.ttf
RUN apk add --no-cache font-dejavu && test -r "$MOLNIYA_PAY_PDF_FONT"
RUN mkdir -p /app /blog-template /data
COPY requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt
