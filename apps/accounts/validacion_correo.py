"""Comprueba si el dominio declara cómo recibir correo, sin contactar buzones."""
import dns.exception
import dns.resolver
from django.core.exceptions import ValidationError


def validar_dominio_correo(email):
    dominio = email.rsplit('@', 1)[-1]
    try:
        resolver = dns.resolver.Resolver()
        resolver.lifetime = 3.0
        resolver.timeout = 1.5
        try:
            registros = resolver.resolve(dominio, 'MX')
        except dns.resolver.NoAnswer:
            # RFC 5321: en ausencia de MX, se puede usar la dirección del dominio.
            for tipo in ('A', 'AAAA'):
                try:
                    if resolver.resolve(dominio, tipo):
                        return
                except dns.resolver.NoAnswer:
                    continue
            raise ValidationError('El dominio del correo no tiene una configuración para recibir mensajes.')
        if not any(str(registro.exchange) != '.' for registro in registros):
            raise ValidationError('El dominio indicado no acepta correo electrónico.')
    except dns.resolver.NXDOMAIN:
        raise ValidationError('El dominio o la extensión del correo no existen. Revísalos e inténtalo de nuevo.') from None
    except (dns.resolver.NoNameservers, dns.exception.Timeout, dns.resolver.NoResolverConfiguration):
        raise ValidationError('No se pudo verificar el dominio del correo. Inténtalo de nuevo más tarde.') from None
