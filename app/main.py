from typing import Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from app.agent.graph import agent
from app.agent.photo import prepare

app = FastAPI(title="VERIFY: ingredient hazard checker")

HTTP_STATUS = {"rate_limit": 429, "daily_limit": 429, "unreadable": 422}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/analyze")
def analyze(image: UploadFile = File(...), product_type: Optional[Literal["edible", "topical"]] = Form(None)):
    try:
        image_b64 = prepare(image.file.read())
    except ValueError as error:
        raise HTTPException(415, str(error)) from error
    report = agent.invoke({"image_b64": image_b64, "product_type": product_type})["report"]
    if report["status"] == "unreadable":
        raise HTTPException(HTTP_STATUS[report["error_kind"]], report["summary"])
    return report
