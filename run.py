import uvicorn

# Levanta las tres apps juntas: perfil en /, Votá Informado en /vota y Che Vecino en /vecino.
if __name__ == "__main__":
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
