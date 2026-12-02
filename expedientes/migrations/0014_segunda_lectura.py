# F78: segunda lectura de páginas dudosas (specs/059-segundo-lector).

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("expedientes", "0013_analisis_sentido"),
    ]

    operations = [
        migrations.CreateModel(
            name="SegundaLectura",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("hash_archivo", models.CharField(db_index=True, max_length=64)),
                ("pagina", models.PositiveIntegerField()),
                ("version", models.CharField(max_length=64)),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("EN_ESPERA", "En espera"),
                            ("PENDIENTE", "Pendiente"),
                            ("LISTA", "Lista"),
                            ("ERROR", "Error"),
                        ],
                        default="EN_ESPERA",
                        max_length=9,
                    ),
                ),
                ("texto", models.TextField(blank=True, default="")),
                ("segundos", models.FloatField(blank=True, null=True)),
                ("imagen", models.TextField(blank=True, default="")),
                ("creado_el", models.DateTimeField(auto_now_add=True)),
                ("leido_el", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("hash_archivo", "pagina", "version"),
                        name="segunda_lectura_por_pagina_y_version",
                    )
                ],
            },
        ),
    ]
