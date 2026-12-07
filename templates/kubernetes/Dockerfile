# Bounded Response's Kubernetes helper (REAL-5, decision D79): standard library and contract_kit only, non-root.
# Vendor contract_kit beside this file first (python dev/vendor_kit.py <this folder>).
FROM python:3.14-slim
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin helper
WORKDIR /helper
COPY k8s_helper.py ./
COPY contract_kit ./contract_kit
USER 10001
ENV PYTHONDONTWRITEBYTECODE=1
EXPOSE 8796
ENTRYPOINT ["python", "-E", "-s", "/helper/k8s_helper.py"]
