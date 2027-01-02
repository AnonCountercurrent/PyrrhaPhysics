# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Español | [Todos los idiomas](README.md)

Un entorno de simulación física de código abierto con aceleración por GPU para la animación de telas de alta fidelidad y los flujos de producción fuera de tiempo real.

El sistema de diagnóstico de Maya 2022 y 2025 toma muestras de la animación, ejecuta un proceso independiente, comprueba los resultados y reproduce las cachés mediante rutas relativas al proyecto. Para verificar el flujo de trabajo, aplica un desplazamiento conocido a las posiciones. Ambas compilaciones predeterminadas funcionan sin CUDA ni bibliotecas de física.

## Instalar desde un ZIP en Windows

El ZIP conjunto se instala una sola vez para Maya 2022 y 2025. Cierra Maya y mueve las instalaciones anteriores de PyrrhaPhysics fuera de las rutas de búsqueda de módulos. Extrae `PyrrhaPhysics.mod` y la carpeta `PyrrhaPhysics` de un único ZIP directamente en `Documents\maya\modules`. Inicia Maya y carga `PyrrhaMaya` en el administrador de complementos. Usa Python 3 en Maya 2022.

## Revisar y ajustar un plano

- En **Simulación**, compruebe la autocolisión de cada colisionador y las separaciones iniciales. [Simule dos prendas a la vez](../../Docs/Layers.md) con materiales independientes y ajuste la fricción de cada prenda con el colisionador. Use **Sección de entrada y análisis de objetivos…** para revisar la entrada, la retirada y el espacio que queda a ambos lados de la punta del dedo. Una fricción nula conserva el contacto normal.
- En **Restricciones**, use **Tirar y soltar…** para revisar el alcance del agarre, los pesos, el área ponderada en reposo y las claves de intensidad. Use **Liberar la tira por segmentos…** para definir intervalos por longitud en reposo. En **Tirar y soltar…**, [Separación neta de agarre…](../../Docs/ShotReview.md#grip-clearance) compara los vértices pintados con el colisionador registrado. Antes de editar los pesos, limite la vista previa a una zona más pequeña por distancia y lado. En un Goal nuevo, **Capturar pose simulada…** copia un objetivo editable a partir de un resultado físico montado para repetir la simulación. En **Simulación**, la opción **Preajuste de tira larga** activa la convergencia estricta, MAS y la predicción de velocidad para todo el grupo de simulación. Conserve la versión anterior y compare la forma del extremo libre después de soltar.
- En **Transferencia**, [compruebe la malla final](../../Docs/ShotReview.md) o una selección de vértices o caras. La opción **Diagnosticar puntos en el visor…** muestra las distancias de recorte de la cámara activa. Cree una vista previa independiente de la corrección de pose o compare las UVs, los materiales y los puntos bloqueados. Antes de exportar una pose corregida, revise la malla completa en todo el intervalo afectado. En **Salida**, use **Releer la última secuencia punto a punto…** para volver a leer las muestras.
- En **Caché**, [localice la primera entrada que cambió y consulte la duración de la tarea](../../Docs/Timing.md). La opción **Ir al subpaso con más iteraciones** lleva al subpaso con más iteraciones de Newton. Una simulación estándar desde el reposo permite 100 iteraciones por subpaso. En **Simulación**, seleccione **Máx. 320 iteraciones** para aumentar el límite sin cambiar la tolerancia. La opción **Convergencia estricta** ya admite 320. Si edita la simulación, deberá recalcularla por completo. Si solo modificó la visualización, vuelva a comprobar la superficie visible y actualice las salidas que dependen de ella.
- Antes de editar, usa las [herramientas de inspección](../../Docs/Inspections.md). **Diagnóstico del agarre…** muestra el error por punto de la versión montada. **Vista previa del refinamiento local…** compara la distribución de los vértices añadidos. Usa **Prever pares…** antes de coser y **Ver pares…** para una costura guardada. **Orden local de capas…** comprueba una zona en la dirección exterior indicada. La vista previa conserva la malla y las costuras. La comprobación inicial sigue determinando si se puede enviar la tarea.

## Compilar en Windows x64

Utilice CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) o posterior y las herramientas de desarrollo de escritorio con C++ de Visual Studio. Ejecute estos comandos en PowerShell desde la raíz del repositorio.

### 1. Proceso independiente (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Módulo de Maya

Utilice Maya 2022 o 2025 junto con los encabezados y las bibliotecas de importación del SDK. Si Maya está instalado en otra ubicación, defina `MAYA_LOCATION_2022` o `MAYA_LOCATION_2025` en la sesión de consola actual.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Compile el proceso independiente una sola vez. Ejecute el bloque correspondiente a cada versión de Maya que utilice. Instale cada archivo `.mll` en su propio directorio de módulo.

**Maya 2022**

```powershell
cmake --preset maya2022
cmake --build --preset maya2022
cmake --install build/worker --config Release --prefix build/stage/2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 --output-on-failure
```

**Maya 2025**

```powershell
cmake --preset maya2025
cmake --build --preset maya2025
cmake --install build/worker --config Release --prefix build/stage/2025
cmake --install build/maya2025 --config Release
ctest --preset maya2025 --output-on-failure
```

Tras modificar los scripts de Python, ejecute `./Tools/Install-MayaScripts.ps1` para actualizar ambos módulos. Añada `-MayaVersion 2025` para actualizar solo Maya 2025.

La prueba básica de Maya usa `mayapy` para cargar, descargar y volver a cargar el complemento preparado, y compara su versión con la del proceso independiente instalado. Para probarlo en un proyecto de Maya existente, añada `-DPYRRHA_TEST_PROJECT="<project root>"` al configurar `maya2022` o `maya2025`. El directorio debe contener `workspace.mel`.

Para probar el módulo de forma interactiva, añada `build/stage/2022` o `build/stage/2025` a `MAYA_MODULE_PATH` antes de iniciar la sesión de Maya. Ejecute el siguiente código en el Python Script Editor de Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Una vez cargado `PyrrhaMaya` en la interfaz de Maya, otras herramientas pueden abrir Physics Manager o traerlo al frente con `maya.cmds.pyrrha_physics_tools()` en Python o `pyrrha_physics_tools;` en MEL. El comando no acepta argumentos.

También puede usar `./Tools/Open-Maya2022.ps1 -Project "<project root>"` o `./Tools/Open-Maya2025.ps1 -Project "<project root>"` para abrir una sesión aislada de Maya con el módulo preparado y el panel Physics Manager. Añada `-Scene "scenes/example.mb"` para abrir una escena de confianza de ese proyecto. Use `-Textured -Camera PortraitCam` para recuperar una vista guardada si la escena contiene el nodo de transformación de la cámara correspondiente. Use un [código de idioma del panel](../../Docs/Localization.md), por ejemplo `-Language zh-TW`, para elegir el idioma de esta sesión. Con `-Frame 60` puede inspeccionar un fotograma entero del intervalo de reproducción. Si la escena contiene luces, añada `-SceneLights` para usarlas en el visor. Para telas oscuras, pruebe `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` con la configuración de color estándar de Maya 2022. Estas opciones solo afectan al visor. Use `-Check` para comprobar la carga en un proceso de prueba independiente que termina al finalizar la comprobación.

Al cargar el complemento se añade un botón **Pyrrha** a la estantería **Custom** de Maya. Haga clic en el emblema rojo para abrir o traer al frente el mismo panel que **Pyrrha > Physics Manager**. La estantería activa sigue seleccionada. Si eliminó la estantería Custom, use el menú.

#### Idioma del panel

Abra **Pyrrha > Physics Manager**. El selector de idioma de la parte superior ofrece [24 opciones](../../Docs/Localization.md), entre ellas el chino simplificado y el tradicional. La primera vez que se abre el panel, utiliza el idioma de la interfaz de Maya. Si ese idioma no está disponible, usa el inglés. Maya recuerda su selección. En un panel acoplado estrecho, se acortan los nombres de las pestañas o aparece un selector de página. Sitúe el puntero sobre una pestaña abreviada para ver el nombre completo.

El ajuste se aplica a las ocho páginas de Physics Manager. Las ventanas de ajuste de un fotograma, vista previa de secuencias, mapas de la secuencia y capas de pliegues cambian de idioma al instante. Se conservan la selección y los resultados pendientes de confirmación. Los menús de Maya, el Attribute Editor, otras herramientas y los mensajes originales del proceso independiente pueden aparecer en otro idioma. Se conservan los nombres de la escena, los comandos, las rutas de caché y los símbolos de las unidades.

### 3. Proceso nativo opcional

Consulte la [compilación de desarrollo con CUDA](../../Docs/CudaDevelopment.md) para conocer el solucionador independiente en C++20, las pruebas de CUDA y el procedimiento de preparación del módulo reservado a desarrolladores.

La [herramienta de revisión de movimiento](../../Docs/Motion.md) utiliza solo la CPU y mide la estabilización y el movimiento residual en las cachés publicadas, incluidos los vértices de salida seleccionados.

### 4. Texturas de poses

Tras montar un resultado físico, seleccione **Pyrrha > Bake Pose Maps…**. La compilación del proceso independiente instala [PyrrhaBakeWorker](../../Docs/PoseBaking.md). Esta herramienta analiza las poses físicas seleccionadas y genera mapas de normales en el espacio tangente, máscaras de riesgo y medidas de desviación superficial para la malla de baja resolución correspondiente.

Para ajustar una malla receptora directa en un fotograma, use **Ajustar un fotograma…** tras la inspección. El [flujo de trabajo de ajuste de pose estática](../../Docs/PoseFit.md) comprueba los objetivos capturados, la separación entre superficies de la misma malla y el error de ajuste. Revise los errores mayores y confirme la instalación para crear un deformador blendShape en Maya. Puede deshacer la operación. El [proceso independiente de ajuste continuo](../../Docs/FitClip.md) también publica y reproduce intervalos de fotogramas ajustados por separado. El modo opcional de verificación del movimiento conserva los ajustes de los fotogramas enteros y comprueba la separación entre poses muestreadas respecto a los objetivos capturados y las caras no adyacentes de la tela. Use **Ajustar y previsualizar secuencia…** para [ajustar un intervalo de fotogramas, volver a abrir un clip y revisarlo en Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) sin reemplazar la animación de la malla receptora. Elija **Mapas de la secuencia…** para [generar mapas y previsualizar una secuencia ajustada](../../Docs/ClipMaps.md#maya-window). El material se conecta a la vista previa independiente. Puede deshacer la conexión en un paso.

Con dos o más mapas RGB16 terminados, use **Pyrrha > Normal Atlas…**. [Elija la pose neutra](../../Docs/NormalAtlas.md#maya-window), revise las capas y exporte una secuencia verificada que combine mapas de normales y de riesgo. Puede preparar el atlas con una escena vacía del proyecto original. Al exportar desde Maya, la numeración de las texturas empieza en 0001. El manifiesto empareja cada fotograma de la escena con su número de archivo. Consulte [cómo sincronizar un nodo de archivo](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Ejecutar el diagnóstico

Cargue el módulo local como se indicó antes. En un proyecto con el eje Y hacia arriba, seleccione una única malla triangulada editable y sin instancias. Use **Pyrrha > Create Cloth**. La animación original se conserva en la forma de entrada intermedia y la forma resultante comparte la misma transformación. **Pyrrha > Physics Manager** muestra las relaciones de la escena, el intervalo de simulación y la lista de cachés. Tanto el Attribute Editor como Physics Manager modifican el mismo nodo del solucionador.

1. Abra **Simulación**, defina un intervalo de fotogramas enteros que incluya ambos extremos y compruebe la escena.
2. Ejecute el diagnóstico. Maya toma muestras de los fotogramas en pasos breves y restablece el tiempo y la selección originales. El proceso independiente suma 1 cm a la coordenada Y global por cada fotograma transcurrido desde el inicio. La malla de origen permanece intacta.
3. En **Caché**, monte la versión deseada. Alterne entre la entrada y la caché, o deshaga el montaje. Desplazar el cursor de tiempo nunca inicia el proceso de cálculo. La comparación de entradas vuelve a calcular el hash de las muestras sin crear una tarea.

Para simular dos prendas con el mismo solucionador, [compruebe la separación inicial entre ellas y ejecute una simulación conjunta](../../Docs/Layers.md#maya) en el modo CUDA de **Simulación**. Monte el par resultante en **Caché** para examinar ambos lados del contacto más próximo.

Para inspeccionar la tela entre fotogramas, active **Registrar subpasos** antes de ejecutar una simulación CUDA con dos o más subpasos por fotograma. Revise el espacio en disco estimado y monte el nuevo resultado **Reproducción de subpasos ×N**. La sección [Reproducción y almacenamiento](../../Docs/SubstepPlayback.md) explica el uso en tareas individuales y conjuntas. La grabación está desactivada de forma predeterminada.

En la [comprobación de la superficie visible](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), pulse **Dividir según la caché**. Deje **Posición en el intervalo** en 0% para revisar los instantes registrados. Repita la comprobación al 50% y al 99% para inspeccionar el punto medio y el instante justo anterior a la muestra siguiente. Por defecto, la tela mantiene la pose anterior mientras los objetos animados pueden seguir moviéndose.

Si hay varias mallas de comparación, elija una en **Objeto de medición**. Seleccione **Separación mínima** o **Cara de comparación** y pulse **Buscar máximo o separación mínima**. Use **Ir a la muestra y seleccionar** para localizar la cara correspondiente. Puede cambiar de malla sin repetir la comprobación.

Con una versión que incluya subpasos ya montada, vaya a **Caché** y pruebe **Interpolación lineal entre subpasos**. Esta opción interpola linealmente las posiciones registradas sin repetir la simulación. En una versión conjunta afecta a ambas prendas a la vez. Revise de nuevo los contactos, ya que la trayectoria recta puede atravesar un obstáculo. Montar una versión desactiva la opción. [Detalles de reproducción](../../Docs/SubstepPlayback.md#between-recorded-poses)

Use **Caché → Comparar versiones de caché…** para comparar dos resultados de la misma prenda. Por defecto se leen los fotogramas enteros. Active [Comparar subpasos registrados en ambas versiones](../../Docs/SubstepPlayback.md#compare-shared-substeps) para comparar solo los instantes registrados en ambas versiones. Por ejemplo, las grabaciones con 6 y 8 subpasos por fotograma coinciden en los fotogramas enteros y en sus puntos medios. El gráfico permite localizar el primer cruce del umbral y el vértice con mayor error sin cambiar las cachés montadas.

Compare primero toda la prenda. Seleccione los vértices de agarre o soporte en la salida de la simulación montada, pulse **Usar vértices seleccionados** y repita la comparación para ver los [picos locales y cruces de umbral](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). Al ir a un pico, la selección registrada se conserva. Pulse **Usar vértices seleccionados** para reemplazarla o **Volver a la malla completa** para borrarla.

La escena guarda una ruta relativa al proyecto en `cache/pyrrha/<jobId>/`. Cuando mueva el proyecto, conserve todo el directorio. Cada tarea individual publica un archivo `result.json` al finalizar. Para los [resultados de simulaciones conjuntas en CUDA](../../Docs/Layers.md), mantenga juntos el directorio del grupo y los de ambas prendas. El archivo compartido `complete.json` publica ambos resultados. Los intentos interrumpidos se guardan aparte. El atributo `pyrCache.outStatus` indica `cache`, `input` o el motivo por el que se volvió a la entrada. Cambiar el identificador o el orden de los triángulos impide el montaje. Consulte [ajustes de las simulaciones físicas y compatibilidad](../../Docs/PhysicalJobs.md) para conocer los parámetros de cada versión y las comprobaciones de reproducción. Si falta un archivo o un fotograma no es válido, se usa la entrada animada.

**Versión de desarrollo.** Los identificadores de tipo de nodo son temporales. Utilice solo escenas de prueba que pueda descartar. Antes de distribuir un complemento o recursos persistentes, obtenga identificadores asignados para Maya. Elija una ruta de proyecto que el propio Maya pueda abrir. En algunas configuraciones de Windows, Maya 2022 y el sistema operativo (OS) usan páginas de códigos distintas.

## Simular una prenda

Prepare el [proceso de cálculo CUDA opcional](../../Docs/CudaDevelopment.md). Tras usar **Crear tela**, abra Physics Manager y compruebe que la prueba de CUDA detecta un dispositivo. El panel tiene ocho páginas denominadas **Ajustes**, **Materiales**, **Restricciones**, **Simulación**, **Caché**, **Transferencia**, **Salida** y **Depuración**.

1. Defina el intervalo y vaya al fotograma inicial. Seleccione la entrada animada para la reproducción. La forma de este fotograma define la superficie inicial. La velocidad inicial es cero. Utilice triángulos bien formados, sin degeneraciones y con una orientación coherente.
2. En **Ajustes**, pulse **Vincular fotograma de reposo**. Esta operación ignora la selección y conserva los vértices fijos si la topología no ha cambiado. En **Restricciones**, seleccione algunos vértices de la prenda y pulse **Fijar selección** para mantenerlos en las coordenadas globales del fotograma de reposo. Puede omitir la fijación de vértices si hay objetivos animados u otras restricciones que sostengan la tela.
3. Cada prenda comienza con un nuevo material físico. En **Materiales** puede asignar un nodo de escena existente y examinar las prendas afectadas antes de editarlo en el Attribute Editor. La opción **Independizar esta prenda** copia los valores y conecta solo esta prenda a la copia. Puede deshacer la operación en un paso. La opción **Guardar como…** guarda una copia sin asignar. Los preajustes ofrecen valores iniciales sin calibración experimental. Edite el grosor total de la prenda en mm. La densidad superficial en g/m², el parámetro de estiramiento en Pa, el de cizalladura y la rigidez a la flexión en N·m pertenecen al material. Para el contacto, el solucionador usa la mitad del grosor total.

   Para conservar un pliegue, elija el material en la lista y pruebe **Tasa de flujo plástico** de 6/s, **Curvatura de cedencia** de 30/m y **Cambio angular máx.** de 85°. Forme el pliegue con un Goal y anime su intensidad hasta llegar a cero. Una tasa de 0 mantiene la elasticidad de la tela. Con **Duración del flujo plástico** en 0, los ángulos naturales pueden variar a lo largo de todo el plano. Introduzca una duración en s para conservar esos ángulos tras la fase inicial de modelado. La función [Plasticidad por flexión](../../Docs/PhysicalJobs.md#bending-plasticity) requiere la compilación de CUDA con el parche aplicado.
4. Si lo desea, seleccione otra malla triangulada y animada y use **Crear colisionador**. La separación inicial debe superar la suma de los dos radios de contacto. En cada subpaso, el proceso de cálculo mueve una superficie de contacto flexible hacia el objetivo. Se comprueban el seguimiento y las distancias de las muestras a la malla visible. Las comprobaciones discretas de distancia no garantizan la separación entre muestras. En **Ajustes**, elija un colisionador y ajuste el radio en mm o el coeficiente de fricción (0.35 por defecto, cero para eliminar la fricción). Desmarque **Activar costura** para omitir el modelo durante la captura sin eliminarlo. La opción **Seleccionar malla** selecciona su malla de entrada. En general, deje activada la opción **Autocolisión**. Si la malla de la mano animada es densa y ha comprobado que hay espacio entre los dedos durante toda la toma, puede desactivar la autocolisión solo para ese colisionador. El contacto con la tela, la autocolisión de la tela y el contacto con otros colisionadores siguen siendo independientes. Compruebe el movimiento de los dedos durante todo el plano antes y después de la simulación.
5. Elija **Simular tela · CUDA** en **Simulación**, ejecute la verificación y la simulación y monte la salida deseada en **Caché**. Para ver el efecto de modificar la flexión, el espesor o los parámetros compartidos, repita la simulación. Las versiones anteriores siguen disponibles sin volver a calcularlas. Un cambio de fotograma nunca actualiza la versión almacenada.

En **Simulación**, **Gravedad Y** establece la aceleración vertical común en m/s² (por defecto, -9.81, o cero sin gravedad). Desmarque **Autocolisión** solo si es aceptable que la prenda se atraviese a sí misma. El contacto externo sigue activo. Estos ajustes y los del colisionador se mantienen constantes durante la simulación. El selector **Precondicionador** utiliza por defecto el método diagonal. Elegir MAS puede reducir el tiempo de cálculo en mallas grandes, aunque requiere más preparación y puede alterar los pliegues. La lista de **Caché** indica el método usado para cada resultado. La visualización superpuesta de **Caché** muestra el radio y la fricción registrados, incluso si cambian los ajustes actuales. Las versiones anteriores siguen disponibles para la reproducción. La comprobación de entradas marca como obsoleta la configuración anterior del solucionador, ya que las nuevas capturas también utilizan una tolerancia más estricta para el sistema lineal. Consulte [tareas de simulación física](../../Docs/PhysicalJobs.md).

El valor predeterminado de **Simulación → Predicción de velocidad** es **Auto · Mallas grandes**. La predicción se activa a partir de 32768 vértices de tela. En simulaciones conjuntas se suman los vértices de ambas prendas. Se excluyen los colisionadores. Para cambiar el ajuste de todo el grupo, seleccione **Siempre activada** o **Siempre desactivada**. La opción **Siempre desactivada** restablece el método de cálculo original. La predicción requiere la [compilación del solucionador CUDA con el parche aplicado](../../Docs/CudaDevelopment.md#velocity-prediction) y puede reducir el número de iteraciones sin cambiar los subpasos ni las tolerancias. Los pliegues pueden desplazarse. Compare las versiones en **Caché** antes de elegir una.

Un mismo solucionador gestiona el intervalo, el número de subpasos y los colisionadores compartidos. Seleccione una prenda en la escena o en Physics Manager para simularla y revisar el resultado. Por defecto, cada prenda se simula por separado. Use **Simular par…** para simular dos juntas. Los materiales físicos no tienen efecto en los shaders de renderizado.

## Iniciar la simulación con gravedad

Después de usar **Vincular fotograma de reposo**, elija **Simulación → Inicialización** para la prenda activa. El modo **Estándar** conserva el inicio habitual sin tensión interna, con vértices fijos, objetivos flexibles o costuras. Si la prenda se apoya en el cuerpo, haga dos simulaciones CUDA independientes con la misma forma inicial, el mismo material y los mismos ajustes de movimiento y gravedad.

1. Active el colisionador. Para **Solo contacto**, libere todos los vértices fijos, quite los objetivos flexibles y desactive las costuras. Obtendrá una simulación de referencia con contacto y sin tensión inicial.
2. Seleccione **Sin caída**. Use **Comprobar soporte inicial…** para revisar las separaciones y seleccionar los vértices candidatos. Con la autocolisión activada, use **Seleccionar las dos caras más próximas de la prenda** para examinar las capas cercanas. Separe los pares con margen nulo o negativo. Repita la simulación. El proceso de cálculo determina la tensión interna una vez antes de avanzar. Las posiciones iniciales y la masa se conservan. Los vértices libres aún pueden deslizarse, elevarse y caer cuando se retira el soporte.
3. Monte cada versión en **Caché**. Revise **Ver métricas de simulación** y use **Seleccionar componente** en una fila que indique un máximo. Si modifica las entradas, ejecute **Comprobar entradas** y repita la simulación para actualizar el estado del material.

Cada parte desconectada necesita apoyo. En los puntos de apoyo sobre el cuerpo, la distancia inicial debe superar la suma de los radios por un margen positivo inferior a 0.5 mm. El ajuste supone reacciones normales de compresión y no depende de la fricción. **Sin caída** también admite vértices fijados explícitamente. Para simular dos prendas a la vez, use **Estándar**. Consulte [configuración, diagnósticos y límites](../../Docs/SagFree.md).

En las nuevas simulaciones con **Sin caída**, los términos positivos del esfuerzo inicial que dependen del cuadrado de la longitud de las aristas se integran de forma implícita durante el movimiento. Las cachés anteriores de **Sin caída v1** siguen siendo reproducibles. Repita la simulación para usar el nuevo método.

## Gestionar los vértices fijos

La sección **Vértices fijos**, en la parte superior de **Restricciones**, indica cuántos vértices fijos tiene la prenda actual. Pulse **Seleccionar vértices fijos** para verlos en Maya. Ajuste la selección y pulse **Reemplazar con la selección** para reemplazar el conjunto completo. La opción **Liberar vértices** libera todos los vértices fijos. Ambas operaciones se pueden deshacer. Se conservan el fotograma de reposo, los pesos de seguimiento y los nodos de restricción. Si cambia la topología, borre el conjunto anterior, vincule la nueva pose de reposo y vuelva a seleccionar los vértices. Repita la simulación para ver los cambios en la caché.

Desde Python en Maya, use `cmds.pyrBindRest(cloth=cloth, restOnly=True)` para vincular solo el fotograma de reposo, `cmds.pyrSetFixedVertices(cloth=cloth)` para reemplazar el conjunto por la selección y `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` para vaciarlo. Por compatibilidad, la llamada original `pyrBindRest` sigue vinculando la pose de reposo y fijando la selección en una sola operación. La opción `noFixed=True` libera todos los vértices fijos durante la vinculación.

## Animar las restricciones

Use la página **Restricciones** o el comando **Pyrrha > Create Constraint**. Seleccione los vértices de la prenda y elija un tipo.

- La intensidad inicial de **Pin · Fijación elástica** es 1. Mantiene los puntos cerca de sus coordenadas globales en el momento de la creación. Los vértices fijados en **Restricciones** tienen prioridad.
- La intensidad inicial de **Attach · Adhesión** es 1 y la de **Grab · Agarre** es 0. En ambos casos, seleccione un Locator, una transformación o una articulación sin instancias y pulse **Usar selección**. Se usa la transformación del objetivo en el fotograma de creación aunque lo elija en otro momento. Cada vértice conserva su propio desfase. Si está visible una caché anterior válida, la pose mostrada define las posiciones de vinculación. Para Grab, **Multiplicador de rigidez del agarre** multiplica la rigidez de este agarre por un factor de 1 a 4. Un valor mayor puede aumentar el alargamiento y el rebote al soltar. Elija un [modo de liberación](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) en **Tirar y soltar…**. Las curvas cuadrática y cúbica reducen antes la intensidad. La opción **Disminución simétrica (curva S)** la cambia despacio en los extremos y más rápido en el centro. Compruebe el rebote al soltar. Las claves posteriores pueden volver a tirar de la tela. Para una liberación definitiva, seleccione **Mantener la intensidad en cero tras soltar hasta F…**. La edición se extiende hasta el final de la simulación. Revise el intervalo antes de volver a activar el reemplazo. Deshacer restaura las claves anteriores. Repita la simulación para ver el nuevo movimiento.
- La restricción **Goal** sigue los vértices con el mismo índice en una malla triangulada animada independiente. Seleccione los vértices de la prenda, cree el Goal, seleccione la malla y pulse **Usar selección**. Conserve los índices de los vértices y el orden de los triángulos en ambas mallas. Cada subpaso usa directamente las coordenadas globales del objetivo, sin desfase de vinculación. Use un Goal por forma, cada uno con sus propios pesos pintados y claves de intensidad. Cuando se superponen objetivos flexibles, sus efectos se suman. Las líneas verdes apuntan a los vértices del objetivo.
- La restricción **Surface · Adhesión** sigue una malla triangulada animada independiente aunque su topología sea distinta. Créela en los vértices seleccionados de la prenda y elija la malla con **Usar selección**. Se conserva la separación original. Si hace falta, ajuste **Desplazamiento normal** en mm. Con **Radio de deslizamiento** en 0, el objetivo permanece en el punto de vinculación. Un valor positivo permite un desplazamiento tangencial local en mm. Los anillos verdes indican dónde empieza a actuar la fuerza de restitución. Use radios pequeños en superficies curvas y añada un colisionador independiente para el contacto. [Adhesión a la superficie y deslizamiento](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- La intensidad inicial de **Hold · Soporte unilateral** es 0. Elija un control rígido cuyo eje +Y local apunte hacia el lado libre. Las alturas registradas al vincular siguen la traslación y la rotación del control. La tela puede deslizarse de lado o separarse hacia arriba. Use **Tirar y soltar…** para aumentar la intensidad gradualmente durante la pose y mantenerla hasta el último fotograma. Revise la silueta y use una geometría de colisión independiente para el contacto. [Sostener el bajo de una prenda en movimiento](../../Docs/ShotReview.md#hold-a-moving-hem)
- La opción **Seguimiento de animación** hace que la zona seleccionada siga la malla de entrada animada. Rellene los pesos de la selección o de toda la prenda y ajuste la intensidad.

Utilice **Suspender la fuerza** en un Pin, Attach, Grab, Goal, Surface o Hold para capturar cada paso con intensidad cero. La curva de animación, los pesos, el movimiento del objetivo y los contactos permanecen intactos. El campo atenuado muestra el valor almacenado. Desmarque la casilla para restaurarlo. Para cada comparación, vuelva a verificar las entradas y repita la simulación. Este ajuste se guarda en `pyrConstraint.muteStrength`, se puede deshacer y afecta a toda la grabación. Para soltar en un fotograma concreto, use la curva de intensidad.

Use **K** para crear una clave de intensidad. Si la intensidad ya está animada, al editarla en Physics Manager se crea una clave en el fotograma actual. Ajuste la curva en el Graph Editor de Maya. Una intensidad nula libera el objetivo y conserva la velocidad simulada. Los pesos estáticos y las intensidades muestreadas están en el intervalo [0, 1]. Su producto multiplica la energía de la restricción flexible de posición. Si varios objetivos actúan sobre un punto, sus contribuciones se suman. Revise los errores de seguimiento de cada uno en `drives.csv`. El solucionador toma muestras en cada subpaso. Si cambia el orden de los triángulos, vuelva a vincular la malla y defina pesos nuevos. Pintar pesos o editar curvas no inicia la simulación.

### Coser piezas y soltar una costura

Abra **Restricciones → Stitch · Costura** o **Pyrrha > Create Constraint > Stitch…**. Seleccione una cadena abierta de aristas y pulse **Guardar lado A**. Seleccione la segunda cadena y pulse **Coser a B**. Para dar una sola puntada, elija un vértice por lado. Por defecto, ambos lados deben tener el mismo número de puntos. Si tienen cantidades distintas, active **Ajustar por longitud de arco** antes de crear la costura. Los dos lados deben tener vértices distintos. Revise las líneas azules en **Depuración** y use **Invertir lado B** si se cruzan.

Los hilos solo ejercen tracción. El valor de **Longitud libre** se expresa en mm y respeta el grosor de la tela si está activada la autocolisión. El tiempo de **Retraso** se cuenta desde el inicio de la simulación. El parámetro **Tensado** controla el cierre y **Cremallera** lo distribuye a lo largo de la costura. Un valor negativo de **Cremallera** invierte el orden. Un valor positivo de **Duración** indica cuántos fotogramas transcurren entre el cierre y la liberación de la costura. Con cero, la costura permanece cerrada. La malla conserva su topología original. Repita la simulación tras modificarla. Para coser dos prendas, use **Simular par…**. Asigne la misma plasticidad por flexión a ambas prendas, active la autocolisión en las dos y elija la inicialización **Estándar**. Consulte los [ajustes y comando de costura](../../Docs/PhysicalJobs.md#stitching).

### Mostrar las restricciones durante la reproducción

En **Depuración**, active **Mostrar restricciones en la vista** para la prenda actual. Use un panel estándar de Viewport 2.0. Puede cambiar de pestaña, modificar la selección o reproducir la animación sin activar la herramienta de pintura.

- Los vértices fijos se muestran en rojo y tienen prioridad sobre las restricciones flexibles.
- El vértice actual de Pin aparece en amarillo. Si se aleja de su posición de vinculación en el espacio global, una cruz naranja indica esa posición y una línea amarilla discontinua la une al vértice.
- Para Hold, las líneas verdes muestran cualquier déficit de altura a lo largo del eje local +Y.
- Grab y Attach aparecen en verde. Los segmentos verdes continuos unen los vértices visibles con sus objetivos actuales e incluyen los desfases de vinculación. Una línea discontinua va del centro ponderado de estos objetivos al origen del control. Si los extremos coinciden, no se dibuja la línea.
- Cada vértice de peso positivo tiene un marcador. Su brillo refleja el producto del peso por la intensidad actual. Un marcador hueco y tenue indica intensidad nula. Los grupos densos usan puntos pequeños y rombos huecos. Use **Pintar pesos** para examinar un canal o el mapa de seguimiento de la entrada.

La visualización superpuesta usa los ajustes actuales de la malla de simulación visible. Después de editar las restricciones, repita la simulación y monte una caché nueva para actualizar el movimiento. Se omiten los paneles que usan otra sustitución de renderizado. Se cierra con Physics Manager y se restablece al abrir o crear una escena.

### Revisar o actualizar una vinculación

Elija un Pin, Attach, Grab o Hold en **Restricciones**. Utilice **Ir al fotograma de vinculación** para ir a su fotograma original. Seleccione la animación de entrada o monte una caché adecuada, luego haga clic en **Comprobar vinculación**. Verifique el origen, el fotograma de muestreo y los subpasos. En el instante exacto de una muestra se ve su pose. Entre muestras se mantiene por defecto el subpaso anterior o, en una caché ordinaria, el fotograma entero anterior. Si está activada la interpolación, revise los dos instantes de origen y el factor de interpolación antes de usar la pose visible. Una caché de una simulación anterior puede ser útil si contiene la pose que busca.

La tabla muestra las distancias en mm entre las posiciones globales guardadas y la tela visible e identifica el vértice con el mayor cambio. El cálculo del RMS usa los pesos pintados salvo en la fila que representa la prenda completa. Las dos últimas filas comparan la pose visible con los objetivos actuales y propuestos antes de aplicar la intensidad. Si cambia el control en el fotograma de vinculación, puede quedar un desfase incluso después de actualizar los puntos. Seleccione el objetivo nuevamente solo si desea reemplazar también su matriz inversa.

La opción **Actualizar posiciones de vinculación** reemplaza todas las posiciones de esta restricción, incluidas las de los puntos de peso cero que pueda pintar más adelante. Se conservan el instante de vinculación, el objetivo, los pesos, las claves de intensidad y la caché montada. Las funciones Deshacer y Rehacer de Maya permiten alternar entre los dos conjuntos de posiciones. Este cambio puede modificar los pliegues y los contactos. Simule otra versión para comparar el movimiento.

En un script, lea el JSON que devuelve `cmds.pyrRebindConstraint(constraint=node)`. Tras revisar la medición, pase el valor de `token` como argumento `confirm` al mismo comando en el mismo fotograma. El comando vuelve a verificar los datos antes de modificarlos. Si la vista previa ha caducado, repita la comprobación.

## Analizar un resultado o un fallo

El selector de calidad solo cambia el número de subpasos por fotograma. Conserva los valores personalizados. Puede editar el mismo atributo en el Attribute Editor. Si falla la simulación, Physics Manager identifica los errores conocidos y permite ir al instante y al objeto indicados mientras los identificadores originales sigan siendo válidos en la escena. La caché anterior sigue montada.

Seleccione una versión de simulación física en **Caché** y pulse **Ver métricas de simulación** para consultar las tablas opcionales de contactos y controles. Verá los errores máximos de seguimiento, los márgenes mínimos tras restar los radios de contacto, la cobertura y los instantes de liberación. Compare el área ponderada en reposo y el error RMS ponderado por área en mallas de distintas densidades. Seleccione el error máximo o su peso pintado y use **Seleccionar componente** para localizar el vértice. Las tablas antiguas pueden carecer de las [columnas de área y peso](../../Docs/PhysicalJobs.md#drive-coverage). En Hold, las medidas de [desplazamiento tangencial y separación del plano](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) indican el movimiento permitido respecto al objetivo móvil. Puede localizar cada pico positivo por separado. Las tablas antiguas pueden omitir estas medidas. Use **Medir el intervalo seleccionado** para aislar la sujeción o la liberación. Si el canal pasa por una intensidad parcial y otra plena, se muestra también el máximo a plena intensidad. En una simulación conjunta, abra **Separación entre prendas… → Métricas de control por prenda…** para localizar el vértice original en cualquiera de las dos prendas. Son muestras discretas del solucionador. Ir a un instante entre fotogramas no crea un nuevo fotograma en la caché. Los archivos CSV son registros de diagnóstico independientes de la verificación de la caché de posiciones. Las nuevas tareas de simulación física con colisionadores incluyen un [registro de contactos](../../Docs/ContactRecording.md) con los objetivos y las posiciones observadas en fotogramas enteros.

Use **Ver colisionadores** en **Caché** para examinar la versión **montada** en Viewport 2.0. La etiqueta del botón identifica la grabación. Elija un colisionador y un fotograma entero. El magenta indica la animación muestreada durante la tarea y el cian, la superficie simulada. Las líneas amarillas muestran la diferencia entre el objetivo y la posición simulada. Puede ampliarlas sin alterar la escala real de ambas superficies ni del máximo indicado en mm. Al mostrar ambas superficies, cada arista se reparte entre ellas. Use **Solo el máximo** para aislar el vector más grande. Presione **Q** para salir. Los datos de contacto faltantes o corruptos no invalidan el resultado de la tela.

## Pintar un mapa de pesos

Use **Pyrrha > Paint Weights** para elegir **Seguimiento de animación** o una restricción concreta de la prenda activa. Cada entrada incluye el nombre del nodo y el objetivo vinculado, si lo hay. También puede usar **Pintar pesos** en la página **Restricciones**. La herramienta muestra temporalmente los pesos en escala de grises sobre la salida de simulación en Viewport 2.0. Los conjuntos de colores, los materiales y el historial de construcción de la malla se conservan.

- El anillo exterior indica el radio en cm. El interior delimita la zona de opacidad máxima. La atenuación sigue las aristas de la malla desde el triángulo tocado. Use **Solo vértices seleccionados** para limitar los cambios a los vértices de esta prenda seleccionados antes de abrir la herramienta.
- Elija reemplazar, sumar (con valores positivos o negativos) o suavizar. Cada trazo usa la mayor cobertura alcanzada en cada vértice. Mover el pincel despacio no acumula aplicaciones en el mismo punto.
- Arrastre para previsualizar y suelte para aplicar el trazo, que puede deshacer en una sola operación. **Esc** cancela el trazo en curso. **Q** cierra la herramienta y restaura la selección. Cambie de canal en Physics Manager. Tras editar, vuelva a comprobar la caché existente. La herramienta también se cierra al iniciar una captura.
- Solo se puede pintar sobre la salida de la simulación. Aísle el objeto para evitar que otros elementos de la escena estorben al seleccionar.

## Transferir la simulación a una malla de visualización

Seleccione una malla poligonal independiente y vincúlela a una prenda con `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. El resultado conserva el orden de los vértices, las UVs, los grupos de sombreado y la animación del objetivo. La correspondencia por vértice queda fijada al inicio de la simulación. Compruebe siempre la separación en la malla final. Consulte [Transferencia a una malla de visualización independiente en Maya](../../Docs/MayaWrap.md) para conocer los comandos, los límites y el método de validación.

## Exportar secuencias de deformación

Use **Pyrrha > Export Deformation…** o la página **Salida** de Physics Manager. Exporte la tela con la caché montada o la geometría de visualización. Se conservan los índices de polígonos y UV, la triangulación de cada muestra, las transformaciones y, si se solicita, la entrada de vinculación. Consulte la [guía de secuencias](../../Docs/Sequence.md) para conocer los comandos de Maya, las reglas de inspección, el formato binario y el lector independiente de Python. La [guía de Alembic](../../Docs/Alembic.md) explica la conversión y la lectura de verificación con el intérprete de Python incluido en Maya 2022 o 2025. Con `Tools/Preview-Alembic.ps1 -MayaVersion 2022` o `Tools/Preview-Alembic.ps1 -MayaVersion 2025` puede examinar una entrega verificada o comparar dos en paralelo sin cargar el módulo Pyrrha en Maya.

## Plano de prueba con elevación del dobladillo

Una vez instalado el proceso de cálculo nativo, ejecute `Tests/Maya/hem_demo.py` con mayapy de Maya 2022 o 2025. Haga que `MAYA_MODULE_PATH` apunte al directorio de instalación provisional y `PYRRHA_TEST_PROJECT` a un proyecto de pruebas desechable. El script genera una camiseta con skinning, un torso y un proxy animado de la palma de la mano. Por defecto, cada ejecución crea cuatro escenas binarias en `scenes/HemLift_<id>` y un directorio correspondiente en `data` con la lista de tareas y las mediciones. La prueba estándar usa 30 fps, seis subpasos por fotograma y un factor de intensidad de 4000 para el control del cuerpo. Estos ajustes son propios de esta escena.

Compare en el fotograma 87 la escena en la que se levanta la prenda y aquella en la que se suelta más tarde. La tercera variante solo cambia la zona que cubre el pincel. El script comprueba los objetivos comunes en cada subpaso, el movimiento después de soltar la prenda, el seguimiento de los contactos, las sumas de comprobación de cada fotograma y la reproducción al volver a abrir las escenas. Ejecute `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` o `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` para obtener las capturas del visor. Ejecute el mismo comando con `-Suite ContactView` en la demostración de cuatro escenas para probar la visualización, el aislamiento de fallos y la limpieza.

Para simular una malla más densa, añada `--segments 4 --pair` al comando mayapy. Se divide cada arista de la malla en reposo en cuatro segmentos (12462 vértices con el perfil predeterminado) y se ejecutan las variantes de caída libre y elevación del dobladillo. Use `--method mas` para activar MAS en todas las variantes de una nueva demostración. Los vértices originales conservan sus identificadores. Para poder comparar las entradas, se registra el triángulo de origen, se interpolan los pesos de skinning y del cuello y se mantienen índices propios para las UVs. El pincel se evalúa sobre cada superficie nueva una vez estabilizada la tela. Compruebe la zona cubierta antes de comparar el movimiento. Si nvidia-smi está disponible, los informes de tiempos incluyen muestras del uso de memoria **en todo el dispositivo**.

Ejecute `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` en una instalación de Python aparte que cuente con [NumPy](https://numpy.org/). Este análisis opcional compara las simulaciones independientes. También mide el movimiento dentro de un triángulo de la malla de baja resolución usando solo la simulación de alta resolución. Este proyecto no distribuye NumPy ni lo carga en Maya.

## Comprobaciones adicionales

- Las pruebas del contrato del proceso de cálculo usan un intérprete independiente de Python 3.7+ con la biblioteca estándar. Si compila con `-DBUILD_TESTING=OFF`, puede prescindir de ese intérprete.
- El ejecutable opcional `ClearanceProbe <job directory> <new.csv> [stride]` mide las distancias de contacto en los fotogramas enteros guardados que contengan datos de ambas superficies. Comprueba por separado cada par de identificadores de triángulos obtenido.
- Las pruebas de Maya crean subproyectos desechables. Las pruebas de CTest cubren el grafo de la escena, el muestreo, la gestión de errores, la ejecución asíncrona y el acceso aleatorio.
- Para la prueba opcional de la interfaz gráfica, abra una nueva sesión de PowerShell y ejecute `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` o `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. La prueba abre y cierra su propia sesión de Maya. Repita con `-Scale 1.5` para revisar la interfaz a otra escala. Con `-Suite Languages` puede comprobar todos los idiomas del panel, los diseños estrechos y las preferencias guardadas. Use `-Physics -Suite Environment` para probar la gravedad, los controles de contacto y la comparación con los ajustes registrados. Añada `-Physics` al conjunto completo para incluir CUDA y la reproducción de contactos. Añada `-Suite Paint` para probar la interacción real en Viewport 2.0, las superposiciones y las mallas grandes. Los registros y capturas permanecen en el proyecto de pruebas.
- Haga que `MAYA_MODULE_PATH` apunte al módulo preparado para la instalación y ejecute `Tests/Maya/benchmark.py` con mayapy de Maya 2022 o 2025. Puede indicar como argumento el nombre de un archivo JSON nuevo para el informe. La prueba mide el tiempo de diagnóstico de 100000 puntos, incluidas las operaciones de entrada y salida (I/O) del equipo anfitrión.

## Organización del código fuente

- `Source/CPP/PyrrhaCore` contiene el código C++ común a ambas compilaciones, independiente de la aplicación anfitriona.
- `Source/CPP/PyrrhaWorker` contiene el ejecutable autónomo que se compila sin Maya.
- `Source/CPP/PyrrhaBake` se ocupa de la inspección en CPU, la generación de imágenes PNG en espacio lineal y la verificación por lotes.
- `Source/CPP/PyrrhaUipc` es el adaptador opcional en C++20 para la simulación nativa con CUDA.
- `Source/CPP/PyrrhaMaya` es el adaptador de Maya SDK. Se compila sin las bibliotecas del solucionador.
- `Source/Python/pyrrha_physics` y `Source/MEL` contienen los scripts y las plantillas de Maya.
- `Packaging`, `cmake` y `Tests` contienen los archivos de empaquetado del módulo, las reglas de compilación y las comprobaciones.

## Código de terceros

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) se incluye en un único archivo de cabecera. La licencia [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) se instala en el directorio de licencias del módulo.

El submódulo de Git [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) está fijado a una revisión concreta para el proceso de cálculo opcional de CUDA. Ejecute el siguiente comando para obtener esa revisión.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

El módulo preparado para su instalación no incluye libuipc. A ese código se le siguen aplicando los documentos originales [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE) y [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE), junto con las condiciones de cada archivo. Entre ellas está la licencia MPL-2.0 para el cálculo de valores propios derivado de Eigen. El Maya SDK es una dependencia externa.
