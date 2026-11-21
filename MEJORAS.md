# Brief para el agente de código: mejorar los patrones de la app de tejido

## 1. Contexto

La app recibe una **foto de una prenda tejida**, la interpreta y genera un **patrón** con el formato que espera quien compra un PDF de patrón: esquema con medidas, gráficos (charts), tabla de talles, materiales, muestra (gauge), instrucciones escritas y terminación.

Quien usa y evalúa el resultado es una tejedora experimentada (la madre del autor, Marcela). Su devolución es la fuente de verdad sobre qué está bien y qué falta. Este documento resume esa devolución, la contrasta con el PDF que generó la app y pide los cambios.

Archivos de referencia (si están disponibles junto a este brief):

| Archivo | Qué es |
|---|---|
| `file-5d232aff.pdf` | PDF generado por la app: "Pullover con canesú circular", 10 páginas, talles XS a 3XL |
| `image-b4f56988.jpg` | Referencia (Google Lens): foto de una muestra jacquard blanco y malva con su gráfico de cuadrícula al lado |
| `image-2c575b8b.jpg` | Referencia (Pinterest, "Jacquardmuster"): fotos de muestras jacquard, cada una con su gráfico completo al costado |
| `image-cd9f55c2.jpg` | Captura de cómo la app mostraba antes los gráficos: uno debajo del otro, separados (Gráfico 2 zigzag, Gráfico 3 rombos, etc.) |
| `image-280f3763.jpg` | Ejemplo que mandó Marcela como modelo a seguir: diagrama completo de un top a crochet, con la forma de la prenda, todos los puntos dibujados y flechas de medidas |
| `image-024b7d51.jpg` | Captura del nuevo gráfico unificado del canesú con los defectos de render de la sección 4: corchete rojo y números encimados, vueltas lisas dibujadas una por una |

## 2. Qué funciona (no romper)

Opinión de Marcela: "en líneas generales está bastante bien". El patrón es largo, y eso es normal por tres razones:

1. La técnica es **top-down** (de arriba hacia abajo, desde el cuello).
2. La técnica elegida es **jacquard** (colorwork con dos o más colores), una de las más difíciles y trabajosas por la complejidad del dibujo y los cambios de lana.
3. **Está bien que incluya las medidas.**

Conservar:

- Esquema de la prenda con letras A a F y tabla de talles y medidas.
- Ficha técnica, materiales, metraje por color, muestra y abreviaturas.
- Instrucciones por secciones (cuello, canesú, separación, cuerpo, mangas, puños, terminación) con la sintaxis "XS (S, M, L, XL, 2XL, 3XL)" y el conteo de puntos entre corchetes al final de cada paso.
- Líneas de "Control: esta parte mide aprox. X cm".
- Aclaración de que el motivo es original y no copia el dibujo exacto de la foto.
- El gráfico unificado del canesú ya implementado: la idea está bien (guardas apiladas en su orden, sector con la repetición marcada, numeración de columnas y vueltas). Lo que falla es el render: ver sección 4.

Marcela también pidió una pieza más: ver cómo se unen las partes (ver sección 3).

## 3. Deficiencia principal: los gráficos no se unen

### 3.1 Lo que dijo Marcela

- La app enseña el dibujo **parte por parte y por separado**, pero **nunca lo une**. Tendría que mostrar el dibujo completo.
- En el ejemplo bueno (crochet, `image-280f3763.jpg`), el gráfico muestra **el patrón completo, aunque sea un sector**. Con eso se entiende cómo se repite el conteo de puntos y el motivo a lo largo de todos los puntos de la prenda.
- En el ejemplo bueno, para llegar a 30 cm se hacen **tres repeticiones del motivo**. Muestra cómo se arma el dibujo completo y después se agregan todos los puntos necesarios.
- Idea de cálculo que dio: un motivo se hace con una cantidad fija de puntos (por ejemplo 20). Si esos 20 puntos miden 10 cm y la pieza debe medir 30 cm, se repite el motivo las veces necesarias.
- Sobre los gráficos separados de la app: si forman el motivo de la foto, **deberían ir uno al lado del otro formando el dibujo completo del pullover**. Preguntó si falta consolidarlos o agregar otro tipo de medidas.
- No sabe si esa técnica de unir tiene un nombre específico. (Ver 3.4: en tejido el concepto que se busca es el **diagrama completo de la prenda o del canesú** y el **gráfico con repetición ("rapport")**.)

### 3.2 Lo que hace hoy el PDF (evidencia)

El PDF define 4 gráficos independientes en páginas 2 a 4:

| Gráfico | Nombre | Repetición | Alto |
|---|---|---|---|
| 1 | crucecitas | 4 pts | 3 vueltas |
| 2 | zigzag | 6 pts | 4 vueltas |
| 3 | rombos | 6 pts | 5 vueltas |
| 4 | damero | 2 pts | 2 vueltas |

Cada uno aparece solo, con su propia leyenda, y debajo una línea de texto "cada vuelta del gráfico se repite alrededor de todo el canesú". Después, en la sección Instrucciones > Canesú, las guardas aparecen intercaladas entre vueltas de aumentos y vueltas lisas.

Problemas concretos:

1. **No existe ningún gráfico unificado del canesú.** Nunca se ve el orden vertical de las guardas (1, 2, 3, 4), ni las vueltas lisas y de aumentos entre ellas, ni cómo queda el conjunto.
2. **No hay un gráfico de la pieza completa** (o de un sector) con el motivo repetido sobre los puntos reales. Falta lo que Marcela llama "el dibujo completo".
3. **El conteo de repeticiones solo está en texto**, por ejemplo "repitiendo 30 (33, 36, 39, 42, 45, 48) veces los 6 pts". No se ve visualmente cuántas veces entra el módulo en cada talle.
4. **Las guardas no se relacionan con las medidas.** No se dice a cuántos cm de altura cae cada guarda, ni cuánto mide cada guarda, ni cuántos cm cubre una repetición. La idea de Marcela (puntos del motivo, cm que miden, repeticiones para llegar al ancho) no aparece.
5. **No hay forma de saber en qué lugar de la prenda va cada motivo** al mirar los gráficos.
6. Contexto de cálculo importante: el número de puntos cambia en cada tramo del canesú (84, 120, 180 y 220 en XS), así que **el módulo de repetición cambia de tamaño de tramo a tramo**. El gráfico unificado tiene que mostrar eso.

### 3.3 Qué implementar

**A. Gráfico unificado del canesú ("diagrama completo")** (prioridad máxima)

- Un solo gráfico, en una página propia, con todas las guardas apiladas en su orden real, de abajo hacia arriba (o de arriba hacia abajo si se decide mostrar la dirección de tejido, ver C).
- **Las vueltas lisas y de aumentos entre guardas no se dibujan vuelta por vuelta.** Colapsar cada tramo de vueltas lisas consecutivas en una sola franja comprimida con una etiqueta del tipo "N vueltas lisas", y marcar cada vuelta de aumentos como una única fila etiquetada (por ejemplo "vuelta de aumentos"). El gráfico tiene que ser mayormente motivo, como en los ejemplos de referencia. Detalle y defectos del intento actual en la sección 4.
- Dibujar el ancho real de un **sector**: como mínimo una repetición completa más una repetición parcial, o tres repeticiones como en el ejemplo de Marcela, con llaves o corchetes que marquen "repetir X veces hasta completar los N puntos". El corchete y su etiqueta van **debajo de la cuadrícula**, nunca encima de las celdas (ver sección 4).
- Las columnas deben estar numeradas, y las vueltas también, con numeración continua a lo largo de todo el canesú. Los números no pueden superponerse con corchetes ni etiquetas.

**B. Cada gráfico dentro de su contexto**

- Mantener los gráficos individuales si sirven como detalle, pero cada uno debe indicar claramente "esta guarda está en las vueltas N a M del canesú, ver gráfico completo en pág. X".
- Poner los gráficos **uno al lado del otro** cuando entren en la hoja, no uno debajo del otro con mucho espacio vacío (hoy cada gráfico ocupa media página con la leyenda repetida).
- No repetir la leyenda de colores en cada gráfico. Una sola leyenda general.

**C. Dirección de lectura**

- Si es top-down en redondo, el gráfico debe reflejar eso y decirlo explícito en el texto. El PDF dice "de abajo hacia arriba y de derecha a izquierda", lo cual es la convención de la lectura de gráficos de tejido en redondo, pero hay que explicar que el tejido avanza hacia abajo en la prenda mientras el gráfico se lee hacia arriba. Agregar una frase simple en el PDF que lo aclare.

**D. Tabla de repeticiones y medidas por guarda**

Para cada guarda, una tabla chica con:

- puntos por repetición (el rapport),
- cantidad de repeticiones por talle,
- puntos totales de la vuelta,
- altura en cm de la guarda (usando la muestra de 18 pts y 24 vueltas = 10 cm),
- ancho en cm de una repetición.

Incluir un pequeño ejemplo de cuenta, tal como lo explicó Marcela: "si el motivo son 20 puntos y 20 puntos miden 10 cm, para 30 cm repetís 3 veces".

**E. Esquema de la prenda con ubicación de las guardas**

- Sobre el dibujo del esquema (página 2), marcar la zona del canesú donde va cada guarda. El ejemplo de crochet de Marcela (`image-280f3763.jpg`) muestra el nivel esperado: forma de la prenda, todos los puntos dibujados y flechas de medida en los dos ejes.
- Evaluar agregar flechas de medida en el gráfico unificado (alto de la guarda y ancho de la repetición).

**F. Aviso de nombres**

- En el texto del PDF, nombrar la técnica con los términos que usa una tejedora: **jacquard / Fair Isle / colorwork**, **gráfico (chart)**, **repetición (rapport, módulo)**, **flotes** (los hilos que se llevan por el revés). Marcela preguntó por el nombre; el documento mismo debería usar el vocabulario correcto y definirlo una vez en Abreviaturas o en Notas.

### 3.4 Criterio de aceptación para este bloque

- Al abrir el PDF, una tejedora puede ver en **una sola página** el dibujo completo del canesú con todas las guardas en su lugar.
- Puede contar visualmente cuántas veces se repite cada módulo y cuadra con el número de repeticiones del texto, para todos los talles.
- Cada guarda dice a qué altura va, en vueltas y en cm.
- Los gráficos individuales ya no ocupan páginas casi vacías.
- El gráfico unificado cumple además el criterio de render de la sección 4.3.

## 4. Defectos de render del gráfico unificado (devolución 21-11-2026)

El agente de código aplicó este brief y generó un nuevo PDF con el gráfico unificado del canesú. La estructura está bien encaminada, pero el render tiene defectos visibles en la captura `image-024b7d51.jpg` (zoom de Leo sobre el gráfico unificado).

### 4.1 Defectos observados

1. **El corchete de repetición y su etiqueta quedan encima del gráfico.** La línea roja del corchete y el texto "repetición de 6 pts" se dibujan sobre la última fila de la cuadrícula, tapando celdas y símbolos X, en vez de ir debajo del gráfico.
2. **Los números de columna se superponen con la etiqueta.** Los números de abajo (18, 17, 16, ... 1) se pisan con el texto "repetición de 6 pts" y quedan ilegibles en esa zona.
3. **Las vueltas lisas se dibujan una por una.** Cada vuelta lisa ocupa su propia fila beige vacía, así que el gráfico es mayormente espacio muerto y las bandas de motivo se ven enanas. En los ejemplos de referencia de Marcela (`image-280f3763.jpg`, `image-2c575b8b.jpg`, `image-b4f56988.jpg`) solo se dibujan las filas del motivo, densas, una celda por punto, sin bandas vacías.

### 4.2 Correcciones requeridas

1. **Comprimir las vueltas lisas.** Colapsar cada tramo de vueltas lisas consecutivas en una sola franja con una etiqueta del tipo "N vueltas lisas" (con la N real). Marcar cada vuelta de aumentos como una única fila etiquetada (por ejemplo "vuelta de aumentos", con su símbolo). El resultado: el gráfico es mayormente motivo, como en las referencias. La numeración de vueltas al costado tiene que seguir siendo continua y correcta: la franja comprimida indica el rango que cubre (por ejemplo "vueltas 19 a 26: 8 vueltas lisas").
2. **Mover el corchete de repetición debajo de la cuadrícula.** El corchete rojo y su etiqueta ("repetición de 6 pts") van completamente por debajo de la última fila del gráfico, con separación clara respecto de las celdas. Nada de líneas ni texto encima de la cuadrícula.
3. **Números de columna legibles.** La numeración de columnas queda en su propia línea, sin superponerse con el corchete ni con ninguna etiqueta. Si el corchete y los números comparten el eje horizontal, ordenarlos en niveles distintos (números pegados a la cuadrícula, corchete y etiqueta más abajo).

### 4.3 Criterio de aceptación para este bloque

- El gráfico unificado se lee tan limpio como los ejemplos de referencia de Marcela a simple vista: ningún texto ni línea superpuestos, los motivos dominan el gráfico y las vueltas lisas están comprimidas.
- Verificación: renderizar el PDF a imagen y revisar la captura a zoom alto. No hay solapamientos, los números de columna y de vuelta se leen completos, y las franjas comprimidas dicen cuántas vueltas cubren.

## 5. Inconsistencias a revisar en el PDF (hipótesis, verificar en el código)

Detectadas leyendo el PDF. No las confirmó Marcela. Revisar cada una antes de tocar nada.

1. **El título y la ficha dicen "Dos agujas, en redondo".** Es una descripción confusa: tejer en redondo se hace con aguja circular o con juego de cinco agujas. Confirmar qué quiere decir y dejar un término claro (por ejemplo "Aguja circular, en redondo").
2. **La foto de la muestra y los gráficos.** En las referencias, el jacquard tiene dos colores con motivos que se repiten y una apariencia continua (zigzags y rombos grandes). El PDF los parte en 4 guardas chicas de 2 a 5 vueltas separadas por muchas vueltas lisas. Revisar si el motor de generación debería producir un motivo continuo más parecido a la foto en vez de guardas aisladas. Esta es una decisión de diseño de Leo; no cambiarla sin confirmar.
3. **El texto "Control: esta parte mide aprox. N cm"** del cuerpo (27 cm) y la manga (29 cm) no suma contra la tabla (largo del cuerpo B = 58.5 cm y manga C = 58.5 cm en talle M, según columna). Verificar cómo se definen B y C (medida total desde hombro o desde el borde del canesú) y que los "Control" sean coherentes con la tabla y con lo que mide la prenda terminada. Probar con todos los talles.
4. **Repetición de la manga.** Hay pasos "Solo talles ..." con listas de talles distintas para cada paso; es fácil que quede un talle sin instrucciones. Agregar un test que, para cada talle, recorra las instrucciones y verifique que el conteo final de puntos de cada vuelta coincide con el número entre corchetes.
5. **Texto de relleno repetido.** Cada sección tiene un párrafo largo de "Estás construyendo..." más "Mirá que...". En la manga derecha y el puño derecho el texto es casi igual al de la izquierda. Considerar reducirlo o decir "igual que la manga izquierda" para acortar el documento, sin sacar los controles útiles.
6. **El puño de la manga izquierda dice "puño derecho"** en el texto introductorio (página 8: "Estás tejiendo el puño derecho"). Es un error de texto: corregir.
7. **Notas y advertencias.** Hay una advertencia sobre una textura de la foto que no está en el catálogo. Revisar si está bien ubicada o debería aparecer arriba, junto a la ficha técnica.

## 6. Tests y verificación esperados

1. **Prueba de consistencia numérica por talle** (los 7 talles): para cada guarda, puntos de la vuelta = rapport x repeticiones. Para cada tramo, los puntos después de aumentos coinciden con los puntos de la siguiente guarda.
2. **Prueba visual del gráfico unificado**: renderizar el PDF a imagen y revisar que no haya textos cortados ni superpuestos, que las columnas y vueltas estén numeradas sin solaparse con corchetes ni etiquetas, que las vueltas lisas aparezcan como franjas comprimidas con su cantidad, y que las repeticiones indicadas coincidan con el dibujo.
3. **Comparar contra los ejemplos de referencia** (`image-b4f56988.jpg`, `image-2c575b8b.jpg`, `image-280f3763.jpg`): el gráfico debe verse al menos tan completo y tan limpio como ellos (cuadrícula con colores o símbolos, numeración, medidas, motivos densos sin bandas vacías).
4. Que la sección de instrucciones siga igual de correcta: no tocar la lógica de aumentos ni de separación de mangas sin tests que confirmen el mismo resultado de antes.

## 7. Orden de trabajo sugerido

1. Correcciones de render del gráfico unificado (sección 4): vueltas lisas comprimidas, corchete debajo de la cuadrícula, números sin superposición.
2. Tabla de repeticiones y medidas por guarda (3.3 D).
3. Maquetación de los gráficos individuales y leyenda única (3.3 B).
4. Esquema con ubicación de guardas y flechas de medida (3.3 E).
5. Textos: dirección de lectura, vocabulario, errores de la sección 5.
6. Tests de la sección 6.

## 8. Fuera de alcance

- No cambiar la técnica (top-down, jacquard) ni el nivel del patrón: Marcela explicó que la complejidad viene de ahí y no es un defecto.
- No eliminar las medidas ni la tabla de talles.
- Para cualquier decisión de diseño que cambie lo que ve el usuario final (por ejemplo, reemplazar las guardas por un motivo continuo), consultar con Leo antes.
