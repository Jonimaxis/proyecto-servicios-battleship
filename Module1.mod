MODULE Module1
    CONST robtarget Target_Home:=[[524.568949714,-0,501.500012978],[0.5,0,0.866025404,0],[0,0,0,0],[9E+09,9E+09,9E+09,9E+09,9E+09,9E+09]];
    !CONST robtarget Target_Line_HL1:=[[43.5,13.5,0],[0,0,1,0],[-1,0,-1,0],[9E+09,9E+09,9E+09,9E+09,9E+09,9E+09]];
    !CONST robtarget Target_Line_HR1:=[[43.5,343.5,0],[0,0,1,0],[0,0,0,0],[9E+09,9E+09,9E+09,9E+09,9E+09,9E+09]];
    !CONST robtarget Target_Line_VD1:=[[283.5,43.5,0],[0,0,1,0],[-1,0,-1,0],[9E+09,9E+09,9E+09,9E+09,9E+09,9E+09]];
    !CONST robtarget Target_Line_VU1:=[[13.499993707,43.500004251,-0.000049784],[-0.000000006,0,1,0.000000004],[-1,0,-1,0],[9E+09,9E+09,9E+09,9E+09,9E+09,9E+09]];
    CONST robtarget Target_00:=[[28.499993707,28.500004251,-0.000049784],[-0.000000006,0,1,0.000000004],[-1,0,-1,0],[9E+09,9E+09,9E+09,9E+09,9E+09,9E+09]];
    
    VAR socketdev serverSocket; ! Variable del servidor del socket para el protocolo TCP/IP.
    VAR socketdev clientSocket; ! Variable del socket cliente.
    VAR string socket_comand := ""; ! Variable para almacenar el comando recibido del cliente.
    
    ! Mensajes que se reciben desde Python (sin ';' al final):
    !   "C3,O"        -> Círculo en C3 (agua).
    !   "C3,X"        -> X en C3 (tocado).
    !   "C2,-,C1,C3"  -> X en C2 (último disparo) y línea de C1 a C3 (barco hundido).
    !   "STOP"        -> Salir del bucle y cerrar el socket.
    ! Respuestas: "DIBUJANDO:<símbolo>" al empezar, "OK" al terminar
    ! o "COMANDO INVALIDO" si el mensaje no es válido.
    
    PROC main()
        VAR robtarget target1; ! Variable para almacenar el punto 1 donde dibujar el símbolo.
        VAR robtarget target2; ! Variable para almacenar el primer extremo del barco hundido.
        VAR robtarget target3; ! Variable para almacenar el segundo extremo del barco hundido.
        VAR string symbol; ! Variable para almacenar el símbolo a dibujar.
        VAR bool command_ok; ! Booleano para verificar que el comando recibido es válido.
        
        ! Inicializar las variables a 0.
        Reset doPaint;
        Reset doClearPaint;
        
        ! --------------- Conexión con Socket ---------------
        SocketCreate serverSocket; ! Crear el servidor del socket.
        SocketBind serverSocket, "127.0.0.1", 5500; ! Conectar el servidor del socket con el puerto y la dirección IP.
        SocketListen serverSocket; ! Comenzar a escuchar mensajes.
        SocketAccept serverSocket, clientSocket, \Time:=WAIT_MAX; ! Aceptar conexiones entrantes.
        TPWrite "Rob1: Conectado al script de Python.";
        ! ---------------------------------------------------
        
        Set doPaint; ! Activar la pintura en la simulación.

        ! Bucle principal:
        WHILE TRUE DO
            SocketReceive clientSocket \Str:=socket_comand, \Time:=WAIT_MAX; ! Recibir el mensaje del socket.
            
            IF socket_comand = "STOP" THEN ! Si se ha recibido el comando de parada, detener el robot.
                SocketSend clientSocket \Str := "STOPING"; 
                EXIT;
            ENDIF
            
            Process_Command socket_comand, target1, target2, target3, symbol, command_ok; ! Procesar el comando recibido.
            
            IF command_ok THEN ! Si el comando recibido es válido.
                SocketSend clientSocket \Str := "DIBUJANDO:" + symbol;
                IF symbol = "X" THEN
                    Draw_X target1; ! Dibujar la posición como tocado.
                
                ELSEIF symbol = "O" THEN
                    Draw_O target1; ! Dibujar la posición como agua.
                
                ELSEIF symbol = "-" THEN
                    Draw_X target1; ! Marcar como tocado la última casilla disparada del barco.
                    Draw_Line target2, target3; ! Dibujar la línea de barco hundido de extremo a extremo.
                ENDIF
                
                MoveL Target_Home,v500,z100,Paint_Tool\WObj:=wobj0; ! Volver a la pose inicial.
                SocketSend clientSocket \Str := "OK"; ! Enviar mensaje de confirmación de ejecución de trayectoria.
            ELSE
                SocketSend clientSocket \Str := "COMANDO INVALIDO";
                TPWrite "Comando recibido inválido: " + socket_comand;
            ENDIF
        ENDWHILE
        
        Reset doPaint; ! Desactivar la pintura en la simulación.
        
        ! Cerrar la conexión por socket.
        SocketClose serverSocket;
        SocketClose clientSocket;
    ENDPROC

    
    ! Función para procesar y descomponer los mensajes recibidos por sockets:
    PROC Process_Command(string socket_command, INOUT robtarget target1, INOUT robtarget target2, INOUT robtarget target3, INOUT string symbol, INOUT bool command_ok)
        VAR string fields{4}; ! Array para almacenar los campos del comando (target1, symbol, target2, target3).
        VAR string current_char;
        VAR string current_field := "";

        VAR num field_count := 1;
        VAR num i;
        
        VAR bool cell_ok;
        command_ok := FALSE;

        ! Recorrer todos los caracteres del comando:
        FOR i FROM 1 TO StrLen(socket_command) DO
            current_char := StrPart(socket_command, i, 1); ! Extraer el carácter actual.

            IF current_char = "," THEN ! Si se ha encontrado una coma:
                fields{field_count} := current_field;
                field_count := field_count + 1;
                current_field := "";

                IF field_count > 4 THEN ! Si hay más de 4 campos en el comando, terminar.
                    TPWrite "Error: demasiados campos";
                    RETURN;
                ENDIF

            ELSE            
                current_field := current_field + current_char; ! Añadir el carácter en el campo actual.
            ENDIF
        ENDFOR

        fields{field_count} := current_field; ! Guardar el ultimo campo.

        IF field_count < 2 OR fields{1} = "" OR fields{2} = "" THEN ! Si el mensaje no tiene al menos 2 campos, terminar.
            TPWrite "Error: comando no valido";
            RETURN;
        ENDIF

        symbol := fields{2}; ! Obtener el simbolo.
        
        ! Comprobar que el numero de campos corresponde al simbolo:
        IF symbol = "X" OR symbol = "O" THEN
            IF field_count <> 2 THEN
                TPWrite "Error: numero de campos incorrecto";
                RETURN;
            ENDIF

        ELSEIF symbol = "-" THEN
            IF field_count <> 4 THEN
                TPWrite "Error: faltan los extremos del barco";
                RETURN;
            ENDIF

        ELSE
            TPWrite "Error: simbolo no valido";
            RETURN;
        ENDIF

        Parse_Cell fields{1}, target1, cell_ok; ! Convertir la primera coordenada.
        
        IF NOT cell_ok THEN
            RETURN;
        ENDIF
    
        IF field_count = 4 THEN ! Convertir los dos extremos del barco.
            Parse_Cell fields{3}, target2, cell_ok;
            
            IF NOT cell_ok THEN
                RETURN;
            ENDIF
            
            Parse_Cell fields{4}, target3, cell_ok;
            
            IF NOT cell_ok THEN
                RETURN;
            ENDIF
        ELSE
            target2 := target1;
            target3 := target1;
        ENDIF

        TPWrite "Coordenada 1: " + fields{1};
        TPWrite "Simbolo: " + symbol;

        IF field_count = 4 THEN
            TPWrite "Extremo 1: " + fields{3};
            TPWrite "Extremo 2: " + fields{4};
        ENDIF
        
        command_ok := TRUE;
    ENDPROC

    
    ! Función para convertir los comandos a posiciones del tablero:
    PROC Parse_Cell(string cell, INOUT robtarget target, INOUT bool cell_ok)
        VAR bool conversion_ok;
        VAR string row;
        VAR string column;

        VAR num row_num;
        VAR num column_num;
        cell_ok := FALSE;
        
        IF StrLen(cell) < 2 OR StrLen(cell) > 3 THEN ! Comprobar la longitud de la coordenada (A1 .. H11):
            TPWrite "Error: coordenada no valida";
            RETURN;
        ENDIF

        row := StrPart(cell, 1, 1);
        column := StrPart(cell, 2, StrLen(cell)-1);

        conversion_ok := StrToVal(column, column_num); ! Convertir columna a numero.
        
        ! Comprobar que la conversión es válida y que la columna está dentro del tablero (1..11):
        IF NOT conversion_ok OR column_num < 1 OR column_num > 11 THEN
            TPWrite "Error: columna no valida";
            RETURN;
        ENDIF

        row_num := StrToByte(row\Char) - StrToByte("A"\Char); ! Convertir fila a numero.
        
        IF row_num < 0 OR row_num > 7 THEN ! Comprobar que la fila está dentro del tablero (A..H).
            TPWrite "Error: fila no valida";
            RETURN;
        ENDIF

        target := Offs(Target_00, 30*(row_num+1), 30*column_num, 0); ! Obtener coordenadas del tablero.
        
        cell_ok := TRUE;
    ENDPROC

    
    ! Función para dibujar una X sobre el tablero:
    PROC Draw_X(robtarget target)
        ! Dibujar diagonal (\) de la X.
        MoveL Offs(target, -10, -10, 10),v500,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse arriba del primer punto de la X.
        MoveL Offs(target, -10, -10, 0),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Bajar al primer punto de la X.
        MoveL Offs(target, 10, 10, 0),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse al segundo punto de la X.
        MoveL Offs(target, 10, 10, 10),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse arriba del segundo punto de la X.
        
        ! Dibujar diagonal (/) de la X.
        MoveL Offs(target, 10, -10, 10),v500,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse arriba del tercer punto de la X.
        MoveL Offs(target, 10, -10, 0),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Bajar al tercer punto de la X.
        MoveL Offs(target, -10, 10, 0),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse al cuarto punto de la X.
        MoveL Offs(target, -10, 10, 10),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse arriba del cuarto punto de la X.
    ENDPROC
    
    
    ! Función para dibujar una O sobre el tablero:
    PROC Draw_O(robtarget target)
        MoveL Offs(target, -10, 0, 10),v500,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse al primer punto del círculo.
        MoveL Offs(target, -10, 0, 0),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Bajar al primer punto.
        
        MoveC Offs(target, 0, -10, 0),Offs(target, 10, 0, 0),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Dibujar primer semicírculo.
        MoveC Offs(target, 0, 10, 0),Offs(target, -10, 0, 0),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Dibujar segundo semicírculo.
        MoveL Offs(target, -10, 0, 10),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse arriba del segundo punto.
    ENDPROC
    

    ! Función para dibujar una línea sobre un barco hundido:
    PROC Draw_Line(robtarget target1, robtarget target2)
        MoveL Offs(target1, 0, 0, 10),v500,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse arriba del primer punto.
        MoveL target1,v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse al primer punto.
        MoveL target2,v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse al segundo punto.
        MoveL Offs(target2, 0, 0, 10),v100,fine,Paint_Tool\WObj:=Workobject_A3; ! Moverse arriba del segundo punto.
    ENDPROC
ENDMODULE
