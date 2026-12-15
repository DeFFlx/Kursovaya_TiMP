FROM python:3.12-alpine
COPY runner.py /opt/runner.py
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["python","-I","-B","/opt/runner.py"]
