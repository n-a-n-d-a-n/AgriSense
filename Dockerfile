FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt requirements.lock ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements.lock
RUN useradd --create-home agrisense && mkdir /var/lib/agrisense && chown agrisense /var/lib/agrisense
COPY . .
ENV AGRISENSE_DATA_DIR=/var/lib/agrisense
USER agrisense
EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.headless=true"]
