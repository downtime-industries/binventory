FROM alpine:3.23

# The Postgres server is only for verify.sh, which restores into a private one.
RUN apk add --no-cache restic postgresql16 postgresql16-client postgresql16-contrib sqlite bash tzdata

COPY backup.sh verify.sh run_loop.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/backup.sh /usr/local/bin/verify.sh /usr/local/bin/run_loop.sh

CMD ["/usr/local/bin/run_loop.sh"]
