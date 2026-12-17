from django.core.management.base import BaseCommand, CommandError

from farmacia.tasks import verificar_alertas_cpm


class Command(BaseCommand):
    help = (
        'Recalcula el CPM móvil de tres meses y envía el resumen de stock bajo '
        'al correo único de farmacia.'
    )

    def handle(self, *args, **options):
        try:
            resultado = verificar_alertas_cpm()
        except Exception as error:
            raise CommandError(f'No se pudo verificar las alertas CPM: {error}') from error

        self.stdout.write(self.style.SUCCESS(resultado))
