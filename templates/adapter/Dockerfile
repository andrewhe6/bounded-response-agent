# The agent-contract adapter for one app (template; O13b). Build context: this folder, with
# contract_kit/ vendored beside adapter.py (python dev/vendor_kit.py <folder> in a clone of Bounded Response)
# and your adapter.json. Pin the base image by digest in your copy.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --system --no-create-home --uid 10001 adapter
WORKDIR /adapter
COPY contract_kit/ /adapter/contract_kit/
COPY adapter.py adapter.json /adapter/
USER 10001
CMD ["python", "/adapter/adapter.py"]
