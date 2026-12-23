# Códigos postales de España

[Read in English](README.md)

Todos los códigos postales de España con su municipio, provincia, comunidad autónoma (CCAA) y unidades poblacionales, listos para usar en JSON o CSV. Un script de Python exporta los niveles y campos que se necesiten.

Fuente: Instituto Nacional de Estadística (INE), a partir del [Callejero del Censo Electoral](https://www.ine.es/prodyser/callejero/) y la [relación de municipios](https://www.ine.es/daco/daco42/codmun/). El INE publica datos nuevos dos veces al año, y este repositorio se actualiza solo.

## Datos

Los archivos de [data/](data/) están sin comprimir, para poder usarlos directamente desde GitHub:

    https://raw.githubusercontent.com/emilibota/spain-zip-codes-relation/master/data/spain_municipality_zipcodes.json

| Archivo | Contenido |
|---|---|
| `spain_municipality_zipcodes.json` | Códigos postales de cada municipio: `{"29076": ["29610", "29612"], ...}` |
| `spain_all_levels_structure.csv` | `ccaa_code`, `province_code`, `municipality_code`, `unit_code`, `zipcode` |
| `spain_ccaa.csv` | `ccaa_code`, `name`, `iso` |
| `spain_provinces.csv` | `province_code`, `ccaa_code`, `name`, `iso` |
| `spain_municipalities.csv` | `municipality_code`, `name` |
| `spain_units.csv` | `municipality_code`, `unit_code`, `name` (núcleo), `entity` (entidad singular) |
| `changelog/AAAA.csv` | Todos los cambios desde enero de 2012, un archivo por año ([formato](#registro-de-cambios)) |

A tener en cuenta:

- Los códigos son texto: hay que conservar los ceros iniciales. Excel y pandas los eliminan por defecto.
- Un código postal puede pertenecer a varios municipios, a veces de provincias distintas.
- `unit_code` solo es único dentro de su municipio, así que hay que cruzar por `municipality_code` y `unit_code`.
- `*Diseminado*` como nombre de unidad indica viviendas dispersas fuera de cualquier núcleo.
- Los códigos se publican tal como los da el INE, errores incluidos: `56662` (municipio `45006`) no es un código postal posible.
- ISO 3166-2 no define provincia para Ceuta y Melilla; se usa su código de ciudad autónoma.

## Exportar

Requiere Python 3.11 o superior, sin dependencias.

    python scripts/export.py --levels NIVEL,... [--info NIVEL=CAMPO,...] [--format json|csv] [--gzip] [--data CARPETA] [-o ARCHIVO]

`--levels` define los niveles, anidados en el orden indicado:

| Nivel | Contenido | Campos para `--info` |
|---|---|---|
| `ccaa` | Comunidad autónoma | `name`, `iso` |
| `province` | Provincia | `name`, `iso` |
| `municipality` | Municipio | `name` |
| `zipcode` | Código postal | |
| `unit` | Unidad poblacional (requiere `municipality` antes) | `name`, `entity` |

- `--info` se puede repetir, una vez por nivel. Sin él, el último nivel es una simple lista de códigos.
- `--format` es `json` (por defecto) o `csv`, con una fila por combinación.
- `--gzip` comprime la salida. Sin `-o`, se escribe en la salida estándar.

Por ejemplo:

    python scripts/export.py --levels ccaa,province,municipality,zipcode \
        --info ccaa=name,iso --info municipality=name -o salida.json

```json
[{"code": "01", "name": "Andalucía", "iso": "ES-AN", "children": [
  {"code": "29", "children": [
    {"code": "29069", "name": "Marbella", "children": ["29601", "29602"]}]}]}]
```

    # Códigos postales de cada municipio, en CSV comprimido
    python scripts/export.py --levels municipality,zipcode --info municipality=name --format csv --gzip -o zipcodes.csv.gz

    # Municipios de cada código postal
    python scripts/export.py --levels zipcode,municipality --info municipality=name

    # Unidades poblacionales de cada código postal
    python scripts/export.py --levels municipality,zipcode,unit --info unit=name

## Actualizar

El workflow [update-data.yml](.github/workflows/update-data.yml) consulta el INE cada lunes y hace commit de los datos nuevos, si los hay. También se puede lanzar desde la pestaña Actions, o ejecutar el script a mano:

    python scripts/update.py [--force]

Busca el último periodo publicado por el INE. Si es nuevo, o el INE lo ha vuelto a publicar, reescribe `data/` (salvo `spain_ccaa.csv` y `spain_provinces.csv`, que son fijos), añade los cambios a `data/changelog/` y actualiza `datapackage.json`. Si no, no cambia nada. Nunca hace commit.

`--force` actualiza aunque no haya novedades. Si falla, termina con un código distinto de cero y deja los archivos como estaban. Si la máquina se apaga en mitad de una actualización, ejecuta `git checkout -- data datapackage.json` y vuelve a intentarlo.

## Registro de cambios

[data/changelog/](data/changelog/) tiene un CSV por año, desde 2012 (que empieza con los cambios de julio), con una fila por cambio. Los periodos nuevos se añaden al final del archivo de su año.

- **Para mantener tus registros al día,** aplica las filas nuevas en orden: cada registro se crea antes que lo que depende de él, y se borra después.
- **Para reconstruir un periodo anterior,** usa `rebuild.py` (sección siguiente). Para hacerlo con tus propias herramientas, parte de los archivos actuales de `data/` y deshaz las filas de la más nueva a la más antigua: un `create` borrando el registro, un `delete` añadiéndolo de nuevo con sus valores, y un `update` restaurando los valores `previous_`.

| Columna | Contenido |
|---|---|
| `period`, `date` | Periodo del INE, y fecha en que se añadió la fila aquí (de 2012 a 2026-07 se añadieron juntas) |
| `action` | `create`, `update` o `delete` |
| `record` | Qué tipo de registro cambia (tabla siguiente) |
| `zipcode`, `municipality_code`, `unit_code` | Clave del registro |
| `name`, `entity` | Valores nuevos (en `delete`, los últimos conocidos) |
| `previous_name`, `previous_entity` | Valores anteriores, solo en `update` |

| `record` | Clave | Valores |
|---|---|---|
| `municipality` | `municipality_code` | `name` |
| `unit` | `municipality_code`, `unit_code` | `name`, `entity` |
| `zipcode_municipality` | `zipcode`, `municipality_code` | |
| `zipcode_unit` | `zipcode`, `municipality_code`, `unit_code` | |

Las columnas que no corresponden al registro quedan vacías. El INE puede volver a publicar un periodo, así que un mismo `period` puede aparecer con varias fechas.

No todos los cambios ocurrieron sobre el terreno. El INE ha cambiado muchas unidades a su nombre oficial, y dos grandes saltos se deben probablemente a cambios en su archivo original: julio de 2021 elimina unas 3.500 unidades, y julio de 2023 unas 700 relaciones entre código postal y municipio.

## Reconstruir un periodo anterior

    python scripts/rebuild.py 2015-07 -o data-2015-07

Escribe los mismos archivos que `data/`, tal como eran en ese periodo, en una carpeta nueva. Vale cualquier periodo desde `2012-01` (mes `01` o `07`). Para exportar a partir de ella, añade `--data`:

    python scripts/export.py --data data-2015-07 --levels municipality,zipcode

## Cruce con otros datos del INE

`unit_code` tiene 7 dígitos, mientras que otros datos del INE, como la [población por unidad poblacional](https://www.ine.es/nomen2/index.do), usan 6. El que sobra es un dígito de control. La estructura es `CCSSDNN`: `CC` entidad colectiva, `SS` entidad singular, `D` dígito de control y `NN` núcleo (99 es diseminado). Eliminando el quinto dígito se obtiene el código de 6.

## Tests

    python -m unittest discover -s scripts

## Licencia y créditos

De uso libre, también comercial:

- **Código:** [MIT](LICENSE).
- **Datos:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.es), según las [condiciones del INE](https://www.ine.es/dyngs/AYU/index.htm?cid=125). Si los reutilizas, cita al INE: "Elaboración propia con datos extraídos del sitio web del INE: www.ine.es". El INE no participa en este proyecto ni lo respalda. La fecha del archivo original del INE está en `ine_source`, dentro de [datapackage.json](datapackage.json).

Por Emili Bota, a partir del dataset original de Iñigo Flores y sus colaboradores.

Si te ahorra algo de tiempo, ¡[invítame a un café](https://buymeacoffee.com/emilibota)! ☕
