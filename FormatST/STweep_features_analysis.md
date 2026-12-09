# STweep 4.3.1: полный разбор настроек и фич (дефолты из сборки)

Дефолты получены рефлексией из `STweep.Formatter.dll`
(STweep.Formatter.Formatter.ST.Settings.STFormattingSettings, скрипт
`_scan_types.ps1`). Это заводские значения, с которыми STweep ставится.

## 1. Отступ и выравнивание (TabsIndentAlignment)

| Настройка | Дефолт |
|---|---|
| IndentStyle | **Spaces** (пробелы, не табулятор!) |
| IndentSize | **4** |
| TabSize | 4 |
| ContinuousLineIndentMultiplier | 1 |
| IndentCasesInCaseStatement | True — метки CASE с отступом от CASE |
| IndentStatementsInCase | True — тело ветви ещё на уровень глубже |
| IndentElseCaseInCaseStatement | False |
| IndentThenInIfStatement | True |
| IndentDoInIfForLoop | False |
| IndentDerivedDataTypesInTypeDeclaration | True |
| IndentLastCommentBeforeElse / BeforeCase | False |
| ParenthesesAlignment (вызов/ФБ/структура/enum/массив) | **Inside** — содержимое скобок выравнивается внутри |
| AlignMultilineConstructs (параметры вызова, присваивания, цепочки операторов...) | все **False** |
| AlignSimilarCodeInColumns (присваивания, EOL-комментарии, объявления...) | все **False** |
| стиль выравнивания при табуляторах | Spaces |

## 2. Пробелы (SpacesSettings)

Вокруг: `+ -` и `* /` = True, сравнения = True, равенства = True,
присваивания (в т.ч. в параметрах и инициализаторах) = True,
комментарии = True.
`BeforeComma` = False, `AfterComma` = **True**,
`BeforeSemiColon` = False, `AroundDot` = **False**,
скобки: снаружи вызова — нет пробела (`BeforeInvocationParentheses` False),
внутри скобок — без пробелов (`InsideInvocationParentheses` False и т.д.),
`BeforeArrayBrackets` = False, `SpacesAroundPragma` = True,
двоеточие в объявлении: пробелы **с обеих сторон** (True/True).

## 3. Пустые строки (BlankLineSettings)

| Место | Дефолт |
|---|---|
| Перед/после однострочного оператора | 0 / 0 |
| Перед/после многострочного оператора | 0 / **1** |
| Перед/после оператора с телом (IF/CASE/FOR...) | **1** / **1** |
| Перед/после однострочного/многострочного объявления | 0 / 0 |
| Перед/после комментариев (одно- и многострочных) | 0 |
| После VAR-блоков | 0 |
| В начале / в конце тела POU | 0 / 0 |
| MaximumBlankLinesToKeepInImplementationCode | **1** — существующие пустые строки схлопываются максимум до 1 |

Ключевая идея политики: пустая строка автоматически добавляется после
многострочного оператора и вокруг операторов с телом; всё остальное
пользователь настраивает сам; «дыры» в коде ограничиваются лимитом.

## 4. Перенос длинных строк (LineBreaksAndWrapping)

| Настройка | Дефолт |
|---|---|
| WrapLongLinesInImplementationCode | True |
| WrapLongLinesAtInImplementationCode | **150** |
| KeepExistingLineBreaksInImplementationCode | **True** |
| Режимы переноса (вызовы, цепочки операторов, массивы, enum, CASE-список, FOR, IF) | BreakIfLineLengthOverFlowOrMultiLine |
| WrapBeforeComma | False |
| PreferWrapBeforeBinaryExpressionOperator | False |
| LineBreakAfterPragma | KeepExisting |
| LineBreakAfterTypeKeyWord | True |
| LinebreakBeforeThen / BeforeDo / LinebreakAfterIf | False |
| PlaceSimpleIfStatementsOnSingleLine | False |
| PlaceStructKeywordOnNewLine | False |
| Max*OnSingleLine (вызовы, массивы, структуры, enum, ФБ) | **5** |
| LineBreak перед/after скобками внутри инициализаторов | False |

## 5. Прочее
KeywordsToUpper = **True** (ключевые слова к верхнему регистру).

## Что из этого уже есть в FormatST v1.3 (stfmt)
- отступ пробелами фиксированной ширины (indent_spaces=4);
- keep_breaks ≈ KeepExistingLineBreaks (True в стфмт = режим сохранения);
- перенос длинных строк (max_line_length, дефолт 120) с переносом после
  `,`/`(` и перед бинарными операторами (≈ PreferWrapBefore...Operator);
- пробелы вокруг операторов/запятых; склейка `; ( ) . [ ]`;
- прагмы {FMT.Disable}/{FMT.Enable} ≈ PRAGMA_BLANKSPACES/LineBreakAfterPragma;
- ключевые слова сохраняются как есть (верхний регистр не навязывается);
- {STweep.Disable}-прагма у STweep — аналог у нас {FMT.Disable}.

## Что добавляет ANTLR (реалистичная дорожная карта)
Дёшево (токены уже есть):
1. KeywordsToUpper/ToLower — нормализация регистра ключевых слов.
2. Политика пустых строк как у STweep (лимит сохраняемых, вставка вокруг
   операторов с телом, после многострочных) — сейчас пустые только схлопываются.
3. Перед/после комментариев: пробел AroundComment, пустые строки вокруг.
4. Before/AfterComma, AroundDot как отдельные настройки.
5. LineBreakAfterPragma, PlaceSimpleIfStatementsOnSingleLine.
Средне (нужен обход дерева, visitor есть — сгенерирован ANTLR):
6. Выравнивание в столбики: присваивания, EOL-комментарии, объявления VAR,
   инициализаторы (главная «фишка» STweep).
7. Выравнивание параметров многострочного вызова (ParenthesesAlignment
   Inside: параметры на уровне после `(`).
8. Max*OnSingleLine: перенос инициализаторов массивов/структур с лимитом
   элементов на строке.
9. IndentCasesInCaseStatement / IndentStatementsInCase — сейчас у нас один
   жёсткий стиль; развести на 2 настройки.
10. ContinuousLineIndentMultiplier — множитель отступа продолжений.
Дорого/спорно:
11. Полная нормализация регистра имён, перестановка объявлений (сортировка
    VAR-блоков — в старом v1.2.2 была), рефакторинг-подобные правки.

## Важные факты о STweep
- сам STweep внутри использует **ANTLR4** (Antlr4.Runtime.Standard.dll в
  package) + свой ST-парсер — тот же подход, что наш v1.3;
- у STweep есть {STweep.Disable}/{STweep.Enable} — наш аналог {FMT.Disable};
- окно опций с живым предпросмотром (live preview) — образец для нашего
  окна настроек; логика сохранения конфигурации у нас своя;
- запуск: контекстное меню или Ctrl+4.
