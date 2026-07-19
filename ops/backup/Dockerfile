FROM alpine:3.19

RUN apk add --no-cache restic postgresql16-client bash tzdata

COPY backup.sh /usr/local/bin/backup.sh
COPY run_loop.sh /usr/local/bin/run_loop.sh
RUN chmod +x /usr/local/bin/backup.sh /usr/local/bin/run_loop.sh

CMD ["/usr/local/bin/run_loop.sh"]
