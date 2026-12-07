from pydantic import BaseModel, Field


class PasswordChangeRequest(BaseModel):
    # Nunca se loguean ni se devuelven. Los largos son los de Auth0 (minimo 8 lo exige la politica de Discordia)
    current_password: str = Field(..., min_length=1, max_length=128, repr=False)
    new_password: str = Field(..., min_length=8, max_length=128, repr=False)
