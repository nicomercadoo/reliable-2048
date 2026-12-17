# Reporte de Tareas del Assignment 1

## Tarea 1

Realizamos tests unitarios para los métodos de las clases `Board` y `Cell`.

## Tarea 2

Corrimos los tests y encontramos los siguientes bugs:
- El constructor de `Cell` no valida que el parámetro `value` sea potencia de 2.
- El método `isLosingGame()` de la clase `Board` no analiza la ultima columna del tablero.
- El constructor de la clase `Board` no controla la validez del argumento `size`.
- El método `moveDown()` de la clase `Board` ignora las celdas ubicadas en la primera fila.

Para cada uno de ellos creamos un issue en GitHub.

## Tarea 3

Para cada bug detectado por los tests, debuggeamos el codigo para encontrar el defecto y corregirlo.

Luego de haber hecho cambios en el código, corrimos los tests para observar que no se haya roto alguna
funcionalidad y efectivamente se corrigió el bug que se intentaba arreglar.

Luego cerramos los issues correspondientes.

## Tarea 4

Analizando la implementación de ambas clases nos dimos cuenta de algunos problemas de diseño:
- En la clase `Board` los métodos para mover compartían gran parte de la lógica. 

    Cambio propuesto: Modularizar la lógica compartida en métodos privados.

- En la clase `Board` el constructor permite crear un tablero de gran tamaño con un valor de victoria bajo. 
Esto hace que el juego se vuelva trivial.

    Cambio Propuesto: Que el constructor tenga además un parámetro para el valor de victoria. Además de agregar los tests que verifiquen las nuevas propiedades sobre el constructor.

- La api de la clase `Board` expone un método para cada tipo de movimiento, esto implica que si se quisiera agregar un movimiento nuevo (o varios) habría que agregar métodos nuevos.

    Cambio Propuesto: Teniendo encuenta de que la clase expone un `enum Direction` se podría hacer un unico método `move(direction  Directon)` el cual dependiendo del parámetro produzca el movimiento correspondiente en el tablero.

    Inconvenientes: El código de dicho método complicaría la lógica existente, y el código se volvería más difícil de entender.

Para cada cambio propuesto y mergeado realizamos los correspondientes tests de regresión.
