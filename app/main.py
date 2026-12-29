import base64
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from app.agent.graph import agent

app = FastAPI(title="VERIFY: ingredient hazard checker")

HTTP_STATUS = {"rate_limit": 429, "unreadable": 422}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/analyze")
def analyze(image: UploadFile = File(...), product_type: Literal["edible", "topical"] = Form("edible")):
    image_b64 = base64.b64encode(image.file.read()).decode()
    report = agent.invoke({"image_b64": image_b64, "product_type": product_type})["report"]
    if report["status"] == "unreadable":
        raise HTTPException(HTTP_STATUS[report["error_kind"]], report["summary"])
    return report
