# grammar_changes.md — наши правки грамматики IEC 61131-3 (диалект CODESYS)

Это **патч-лист**: полный перечень изменений, которые мы внесли в стороннюю
грамматику `IEC611313ANTLRParser` (TUM, институт AIS; основа — verifaps-lib
KIT/KASTEL; лицензия GPL v3) ради поддержки синтаксиса, который CODESYS 3.5
принимает, а «чистый» TUM-вариант — нет.

- **База (апстрим):** `IEC611313antlr/IEC61131Lexer.g4` и
  `IEC611313antlr/IEC61131Parser.g4` из репозитория
  `IEC611313ANTLRParser` (git), «как есть» — плюс правки ниже.
  В этом репозитории файлы лежат в `grammar/` (с изменениями; каждая
  правка помечена рядом комментарием `//Наша правка`).
- **Что из апстрима используется:** только два `.g4`. C#-проект
  (csproj/sln), `ThrowingErrorListener.cs`, `packages.config`, лого и
  лицензионные файлы — не нужны, не используются.
- **Даты/версии:** правки 1–12 — внесены на этапе разработки движка; правки
  13–16 — добавлены в **v1.9.0** (см. `История_версий.md`).

## Как проверить, что именно изменено (и вернуться к чистому)

В каталоге `FormatST\IEC611313ANTLRParser`:

```
git diff --stat                                  # объём: 2 файла, ~+61/−9
git diff IEC611313antlr/IEC61131Lexer.g4         # лексер (2 правки)
git diff IEC611313antlr/IEC61131Parser.g4        # парсер (правки ниже)
git checkout -- IEC611313antlr/IEC61131Lexer.g4  # вернуть один файл к апстриму
git checkout -- IEC611313antlr/IEC61131Parser.g4
```

Каждая правка в `.g4` помечена рядом комментарием `//Наша правка`.

## Как перегенерировать код после правки `.g4`

Генератор — ANTLR 4.13.2 (`antlr4-4.13.2-complete.jar`, нужен JDK).
Сгенерированные файлы кладутся в `gen_py` (Python) и `gen_cs` (C#);
`STParserNet.dll` собирается из `gen_cs` скриптом `build_parser_dll.py`.

```
java -jar <antlr4-4.13.2-complete.jar> ^
     -visitor -Dlanguage=Python3 -o <out_py>  IEC61131Lexer.g4 IEC61131Parser.g4
java -jar <antlr4-4.13.2-complete.jar> ^
     -visitor -Dlanguage=CSharp  -o <out_cs>  IEC61131Lexer.g4 IEC61131Parser.g4
```

Затем: скопировать `gen_py` / `gen_cs` на место и `python build_parser_dll.py`.
`-visitor` обязателен (движок работает на посетителях).

## Чем проверяем, что ничего не сломано

- `python FormatST\test_stfmt.py` — 45 проверок движка (CPython).
- `FormatST\IronPython\net45\ipy.exe FormatST\test_ironpython_fmt.py` — 14 (IronPython + STParserNet.dll).
- `python FormatST\test_corpus_fmt.py [дамп]` — корпус 1019 POU; ожидаемо **1015 OK / 4 FAIL**
  (все 4 — `TASK` как имя переменной, класс B, намеренно не чинится).

---

## Лексер — `IEC61131Lexer.g4` (2 правки)

### L1. Токен `REFERENCE`
```
REF_TO : R E F UNDERSCORE T O;
+REFERENCE : R E F E R E N C E;
```
Кодесис 3.5 пишет `REFERENCE TO`, в апстриме была только старая запись `REF_TO`
(`REF_TO`). Без токена слово `REFERENCE` шло как `IDENTIFIER` и типы
`POINTER REFERENCE TO X` падали в разборе. Используется в правиле
`reference_specification` (парсер, правка P8).

### L2. Кириллица и латиница с диакритикой в идентификаторах
```
fragment Vowels :
-   Ä | Ö | Ü
+   Ä | Ö | Ü | '\u0400'..'\u04FF' | '\u00C0'..'\u00FF'
;
```
Правило `IDENTIFIER` строится как `([a-zA-Z_] | Vowels) ([$a-zA-Z0-9_] | Vowels)*`.
`Vowels` — фрагмент (кусочек правила, не отдельный токен) с историческим
названием «гласные»; по сути — дополнительный набор букв с диакритикой. До правки
там были только немецкие умлауты `Ä Ö Ü`. Добавили:
- `'\u0400'..'\u04FF'` — весь кириллический блок Unicode (А–Я, а–я, Ёё);
- `'\u00C0'..'\u00FF'` — блок Latin-1 Supplement (à á â ä … ÿ; включает и прежние
  `Ä Ö Ü`, и `é ç ñ`).

Зачем: CODESYS принимает идентификаторы с кириллицей; в проектах встречаются русские
имена POU/переменных. Без правки они токенизировались в `ERROR_CHAR` и весь POU падал.
Правка — **расширение** множества допустимых идентификаторов (надмножество):
ни одно уже легальное имя не меняется.

---

## Парсер — `IEC61131Parser.g4` (правки P1–P14)

### P1. Тип-имена с точками `A.B.C` — новое правило `qualified_type_name`
```
non_generic_type_name
:
    elementary_type_name
    | IDENTIFIER
+   | qualified_type_name
;
+qualified_type_name
+:
+   IDENTIFIER ( DOT IDENTIFIER )+
;
```
Кодесис позволяет ссылаться на типы из других POU/пространств `A.B.C`.

### P2. `type_declaration` — разветвление `pointer_specification`
```
    | reference_specification
+   | pointer_specification
    | data_type_name
```

### P3. `initializations` — инициализация из квалификарованного имени + круглые скобки
```
-   | IDENTIFIER #initializations_identifier
+   | IDENTIFIER ( DOT IDENTIFIER )* #initializations_identifier
    | array_initialization #initializations_array_initialization
    | structure_initialization #initializations_structure_initialization
+   | LPAREN cexpr RPAREN #initializations_parenexpr
```
Инициализация константой из другого POU (`GVL1.CONST_X`) и в скобках.

### P4. Новое правило `cexpr` — константное выражение в инициализаторе
```
+cexpr
+:
+   cexpr op=(PLUS | MINUS | MULT | DIV | MOD) cexpr
+   | IDENTIFIER LPAREN ( cexpr ( COMMA cexpr )* )? RPAREN
+   | LPAREN cexpr RPAREN
+   | constant
+   | IDENTIFIER ( DOT IDENTIFIER )* ( LBRACKET cexpr RBRACKET )*
;
```
Чтобы шли `(SIZEOF('$N') - 1)`, `1024*1024`, вызовы константных функций.

### P5. `subrange` — границы через `subrange_bound`
```
 subrange
 :
-   c=integer RANGE d=integer
+   c=subrange_bound RANGE d=subrange_bound
+;
+subrange_bound
+:
+   cexpr
```
Диапазоны, где граница — константное выражение (`STRING(0..255)` и т.п.).

### P6. `array_initial_element` — доп. ветка `cexpr`
```
    | array_initialization
+   | cexpr
```

### P7. `string_type_declaration` — длина в скобках
```
 string_type_declaration
 :
    baseType=(STRING|WSTRING)
-   ( LBRACKET integer RBRACKET )?
+   ( ( LBRACKET integer RBRACKET )
+   | ( LPAREN integer RPAREN )
+   )?
```
`STRING[n]` и `STRING(n)`.

### P8. Новое правило `pointer_specification` + расширение `reference_specification`
```
+pointer_specification
+:
+   POINTER TO ( pointer_specification
+              | non_generic_type_name
+              | string_type_declaration
+              | array_specification )
;
```
```
 reference_specification
 :
-   REF_TO data_type_name //type_declaration
+   ( REFERENCE TO | REF_TO ) ( pointer_specification
+                           | non_generic_type_name
+                           | string_type_declaration
+                           | array_specification )
;
```
`POINTER TO X` и `POINTER REFERENCE TO X` (ссылочный указатель). Связано с L1.

### P9. `variable_keyword` — `VAR_TEMP` и атрибут `PERSISTENT`
```
     | VAR_EXTERNAL
     | VAR_GLOBAL
+    | VAR_TEMP
    )
    ( CONSTANT
    | RETAIN
    | NON_RETAIN
+   | PERSISTENT
    )?
```

### P10. Битовый доступ `var.0` — `symbolic_variable`
```
    (
        DOT other=symbolic_variable
+       | DOT bit_index=integer  // битовый доступ CODESYS: var.0, Temp.6
    )?
```

### P11. (v1.9.0, класс C) Приписывание в условии — `expression`
```
    | left=expression op=XOR right=expression
    #binaryXORExpr
+   //Наша правка (класс C): приписывание допустимо в условии
+   //(WHILE/IF/UNTIL/аргументы вызова), как в CODESYS:
+   //  WHILE (p := f()) <> 0 DO ...
+   | left=variable op=ASSIGN right=expression
+   #assignmentExpr
    //BASE CASE
    | primary_expression
```
Поставлена с самой слабой связью (после `binaryXORExpr`), чтобы приписывание
читалось в последних.

### P12. (v1.9.0) Хвостовая запятая в вызове — `invocation`
```
        (expression | param_assignment)
        (COMMA (expression | param_assignment))*
+       (COMMA)?   //Наша правка: хвостовая запятая в вызове (CODESYS допускает)
```
`fb(a := 1, b => x, )` встречалось в корпусе (ClientManager).

### P13. (v1.9.0, класс D) Входной параметр без значения — `param_assignment`
```
 param_assignment
 :
-   id=IDENTIFIER ARROW_RIGHT v=variable
-   | (id=IDENTIFIER ASSIGN)? expression
+   id=IDENTIFIER ARROW_RIGHT (v=variable)?
+   //Наша правка (класс D): входной параметр без значения
+   //(fb(in1 := , in2 := 2)) — допустимо в CODESYS;
+   //значение допустимо пустым только в именованной ветке,
+   //чтобы не появилось пустое совпадение для f(,,).
+   | id=IDENTIFIER ASSIGN (v2=expression)?
+   | expression
;
```
Пустое значение допустимо только в именованной ветке — для `f(,,)` пустого
совпадения не появилось (отрицательный тест пройден).

### P14. `case_condition` — имена через `variable_names`
```
     | integer
     | cast
-   | IDENTIFIER
+   | a=variable_names (DOT b+=variable_names)*
```
CASE по квалификарованному имени / списку имён.

---

## Намеренно НЕ исправлено

- **Класс B (4 POU):** `TASK` как имя переменной. `TASK` — ключевое слово в лексере;
  CODESYS сам такое принимает (проект StandOMO), но в нашей грамматике это артефакт.
  Решение пользователя: не чинить (использование зарезервированного слова именем —
  плохой стиль). Эти 4 POU остаются единственными FAIL в корпусе 1015/4.
