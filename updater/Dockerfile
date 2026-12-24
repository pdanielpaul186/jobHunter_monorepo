FROM docker:27-cli

RUN apk add --no-cache bash curl git python3

COPY updater/run-update.sh /usr/local/bin/run-update.sh
RUN chmod +x /usr/local/bin/run-update.sh

WORKDIR /project
ENTRYPOINT ["/bin/bash", "/usr/local/bin/run-update.sh"]
