# The offline personal document reader is never deployed in the public docproc worker.
FROM ubuntu:24.04@sha256:68ee22004a9109b44973313b02ff7b1de250f1de0f5ecb628d73f579aaff33ac
RUN apt-get update && apt-get install -y --no-install-recommends python3 poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY docproc.py /app/docproc.py
USER 65531:65531
ENTRYPOINT ["python3", "-I", "-B", "/app/docproc.py"]
