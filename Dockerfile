FROM mcr.microsoft.com/playwright/python:v1.58.0-noble AS test_dependencies

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && playwright install chromium

FROM test_dependencies AS portal
COPY . .

EXPOSE 5000

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-5000}"]

FROM test_dependencies AS selenium_runner
ARG CHROME_VERSION=159.0.8154.59
RUN pip install --no-cache-dir selenium \
    && python -c 'import pathlib, sys, urllib.request, zipfile; base = "https://storage.googleapis.com/chrome-for-testing-public/" + sys.argv[1] + "/linux64/"; root = pathlib.Path("/opt/selenium"); root.mkdir(); names = ("chrome-headless-shell", "chromedriver"); [(urllib.request.urlretrieve(base + name + "-linux64.zip", "/tmp/" + name + ".zip"), zipfile.ZipFile("/tmp/" + name + ".zip").extractall(root), (pathlib.Path("/tmp") / (name + ".zip")).unlink(), (root / (name + "-linux64") / name).chmod(0o755)) for name in names]' "$CHROME_VERSION"
ENV SE_CHROMEDRIVER=/opt/selenium/chromedriver-linux64/chromedriver
ENV QA_CHROME_BINARY=/opt/selenium/chrome-headless-shell-linux64/chrome-headless-shell
