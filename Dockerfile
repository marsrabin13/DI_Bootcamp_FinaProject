# API only. The Streamlit app is deployed on Streamlit Community Cloud, or run with: streamlit run app/streamlit_app.py
FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN grep -v -E "^(streamlit|mcp)" requirements.txt > api.txt && pip install --no-cache-dir -r api.txt
COPY src ./src
COPY data/runtime ./data/runtime
COPY models/runtime ./models/runtime
ENV PYTHONPATH=/srv/src PYTHONUNBUFFERED=1 PORT=8000
RUN useradd --no-create-home bidscope
USER bidscope
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn bidscope.api.main:app --host 0.0.0.0 --port ${PORT}"]
