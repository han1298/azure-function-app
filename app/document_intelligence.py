import os
import io
import json
import tempfile
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential
from azure.ai.documentintelligence.models import AnalyzeOutputOption
from app.config import DI_ENDPOINT, DI_API_KEY
from app.storage import upload_file
from app.state_management import save_mapping

def analyze_pdf_bytes_and_upload(pdf_bytes: bytes, base_name: str, sp_id: str, id_mapping: dict):
    client = DocumentIntelligenceClient(
        endpoint=DI_ENDPOINT,
        credential=AzureKeyCredential(DI_API_KEY)
    )
    
    with io.BytesIO(pdf_bytes) as fh:
        poller = client.begin_analyze_document(
            model_id="prebuilt-layout",
            body=fh,
            output=[AnalyzeOutputOption.FIGURES]
        )
        result = poller.result()
        
    structured_output = result.as_dict()
    tmp_json = os.path.join(tempfile.gettempdir(), f"{base_name}_analysis.json")
    
    with open(tmp_json, "w", encoding="utf-8") as jf:
        json.dump(structured_output, jf, indent=4, ensure_ascii=False)

    upload_file(f"{base_name}_analysis.json", tmp_json)
    id_mapping[sp_id] = f"{base_name}_analysis.json"
    save_mapping(id_mapping)

    try:
        os.remove(tmp_json)
    except Exception:
        pass
