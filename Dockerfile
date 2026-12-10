FROM python:3.13-alpine
WORKDIR /app
COPY server.py .
EXPOSE 443
ENV PORT=443
CMD ["python", "server.py"]
