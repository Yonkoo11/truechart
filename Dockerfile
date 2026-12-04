FROM python:3.12-slim
WORKDIR /app
COPY core core
COPY server server
COPY web web
# set TC_TRUST_PROXY=1 at run time only when a reverse proxy that appends the client address is in front
ENV TC_HOST=0.0.0.0
EXPOSE 8787
CMD ["python3", "server/app.py", "8787"]
