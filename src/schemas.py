from pydantic import BaseModel, Field


class PrefillRequest(BaseModel):
    email_text: str
    model: str = Field(default="deepseek/deepseek-chat-v3-0324:free")


class SuccessResponse(BaseModel):
    success: bool
    message: str


class ErrorResponse(BaseModel):
    success: bool = False
    message: str