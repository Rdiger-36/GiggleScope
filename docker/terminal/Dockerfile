FROM alpine:3.25
RUN apk add --no-cache ttyd openssh-client-default && adduser -D -u 1000 terminal && install -d -o 1000 -g 1000 -m 700 /run/terminal /key
COPY start.sh connect.sh /usr/local/bin/
# Group 0: ttyd sets the socket file to 660, GiggleScope runs with group 0 and may open it that way
USER 1000:0
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s CMD ["test", "-S", "/run/terminal/ttyd.sock"]
CMD ["sh", "/usr/local/bin/start.sh"]
