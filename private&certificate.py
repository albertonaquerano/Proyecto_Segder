# certificado y clave privada con OpenSSL: David Herranz y Juan Jesus Perez Caballero

from OpenSSL import crypto


def cert_gen(KEY_FILE="private.key", CERT_FILE="selfsigned.crt"):
    k = crypto.PKey()
    k.generate_key(crypto.TYPE_RSA, 4096) # general clave RSA 4096 bits

    # Certificado autofirmado con datos personalizados
    cert = crypto.X509()
    cert.get_subject().C = "ES"
    cert.get_subject().ST = "Valencia"
    cert.get_subject().L = "Valencia"
    cert.get_subject().O = "UPV"
    cert.get_subject().OU = "SEGDER"
    cert.get_subject().CN = "localhost"
    cert.get_subject().emailAddress = "dherher1@teleco.upv.es"
    cert.set_serial_number(0)
    cert.gmtime_adj_notBefore(0)
    cert.gmtime_adj_notAfter(10 * 365 * 24 * 60 * 60)
    cert.set_issuer(cert.get_subject())
    cert.set_pubkey(k)
    cert.sign(k, "sha512")

    with open(CERT_FILE, "wt") as f: # abrir el certificado y escribir
        f.write(crypto.dump_certificate(crypto.FILETYPE_PEM, cert).decode("utf-8"))
    with open(KEY_FILE, "wt") as f: # abrir la clabe privada y escribir
        f.write(crypto.dump_privatekey(crypto.FILETYPE_PEM, k).decode("utf8"))


cert_gen()
print("Generados private.key y selfsigned.crt")