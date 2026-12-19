"""Genera el par de claves VAPID para los avisos push. Se corre UNA sola vez:

    python generar_claves_push.py

Copiá las dos líneas al .env y a las variables de Render. Si las cambiás después, los celulares que ya
activaron avisos dejan de recibirlos hasta que los vuelvan a activar.
"""
from pushkit import generate_keys

pub, priv = generate_keys()
print("# Avisos push (Votá Informado y Che Vecino)")
print(f"VAPID_PUBLIC_KEY={pub}")
print(f"VAPID_PRIVATE_KEY={priv}")
print("VAPID_CONTACTO=mailto:tu-mail@ejemplo.com")
