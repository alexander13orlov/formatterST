parser grammar IEC61131Parser;

options {tokenVocab = IEC61131Lexer;}

start
:
	(library_element_declaration)*
;

namespace_declaration
:
	NAMESPACE  INTERNAL? full_qualified_identifier using_directive* namespace_elements
;

namespace_elements
:
	  data_type_declaration
	| function_declaration
	| class_declaration
	| interface_declaration
	| function_block_declaration
	//not allowed | program_declaration
	| namespace_declaration
;

full_qualified_identifier
:
	IDENTIFIER ( '.' IDENTIFIER)*
;

using_directive
:
	USING  full_qualified_identifier( COMMA full_qualified_identifier )* SEMICOLON
;

library_element_declaration
:
	  data_type_declaration
	| function_declaration
  | class_declaration
  | interface_declaration
	| function_block_declaration
	| program_declaration
	| global_variable_list_declaration
	| method //Наша правка (v1.18.0, P17): METHOD на верхнем уровне — секции объявлений методов (FB_Exit и т.п.)
  | namespace_declaration
//	| configuration_declaration
;

constant
:
	integer
	| real
	| string
	| time
	| timeofday
	| date
	| datetime
	| cast
	| bits
	| ref_null
	| reference_value
;

cast: CAST_LITERAL;
integer : MINUS? INTEGER_LITERAL;
bits : BITS_LITERAL;
real : MINUS? REAL_LITERAL;

string
:
	tok =
	( WSTRING_LITERAL
	| STRING_LITERAL
	)
;

time:	TIME_LITERAL;
timeofday: 	TOD_LITERAL;
date: DATE_LITERAL;
datetime: DATETIME;
ref_null: NULL;

data_type_name
:
	non_generic_type_name
	| generic_type_name
;

non_generic_type_name
:
	elementary_type_name
	| IDENTIFIER
	| qualified_type_name
;

qualified_type_name
:
	IDENTIFIER ( DOT IDENTIFIER )+
;

elementary_type_name
:
	numeric_type_name
	| date_type_name
	| bit_string_type_name
	| STRING
	| WSTRING
	| TIME
	| ANY
	| ANY_BIT
	| ANY_INT
;

numeric_type_name
:
	integer_type_name
	| real_type_name
;

integer_type_name
:
	signed_integer_type_name
	| unsigned_integer_type_name
;

signed_integer_type_name
:
	SINT
	| INT
	| DINT
	| LINT
;

unsigned_integer_type_name
:
	USINT
	| UINT
	| UDINT
	| ULINT
;

real_type_name
:
	REAL
	| LREAL
;

date_type_name
:
	DATE
	| TIME_OF_DAY
	| DATE_AND_TIME
	| DT
;

bit_string_type_name
:
	BOOL
	| BYTE
	| WORD
	| DWORD
	| LWORD
;

generic_type_name
:
	ANY
	| ANY_DERIVED
	| ANY_ELEMENTARY
	| ANY_MAGNITUDE
	| ANY_NUM
	| ANY_REAL
	| ANY_INT
	| ANY_BIT
	| ANY_STRING
	| ANY_DATE
;

data_type_declaration
:
	TYPE (IDENTIFIER COLON type_declaration SEMICOLON?)+ END_TYPE //Наша правка (v1.18.0, P15): SEMICOLON? — CODESYS допускает END_STRUCT прямо перед END_TYPE
;

type_declaration
:
	( array_specification
	| string_type_declaration
	| subrange_spec_init
	| structure_declaration
	| union_declaration //Наша правка (v1.18.0, P16): объединения CODESYS
	| enumerated_specification
	| reference_specification
	| pointer_specification
	| data_type_name
	  ( R_EDGE
	  | F_EDGE
	  )?
	| enumerated_specification
	)
	( ASSIGN i=initializations)?
;


//region initializations
initializations
:
	constant #initializations_constant
	| IDENTIFIER ( DOT IDENTIFIER )* #initializations_identifier
	| array_initialization #initializations_array_initialization
	| structure_initialization #initializations_structure_initialization
	| LPAREN cexpr RPAREN #initializations_parenexpr
	//Наша правка (v1.20.2, P26): инициализация значением THIS/SUPER
	//  (pThis : POINTER TO myAsyncFB := THIS)
	| THIS #initializations_this
	| SUPER #initializations_super
;

// константное выражение в инициализаторе: (SIZEOF('$N') - 1), 1024*1024,
// вызовы константных функций
cexpr
:
	cexpr op=(PLUS | MINUS | MULT | DIV | MOD) cexpr
	| IDENTIFIER LPAREN ( cexpr ( COMMA cexpr )* )? RPAREN
	| LPAREN cexpr RPAREN
	| constant
	| IDENTIFIER ( DOT IDENTIFIER )* ( LBRACKET cexpr RBRACKET )*
;

subrange_spec_init
:
	integer_type_name LPAREN subrange RPAREN
;

subrange
:
	 c=subrange_bound RANGE d=subrange_bound
;

subrange_bound
:
	cexpr
;

enumerated_specification
:
	(LPAREN
			value+=(IDENTIFIER | ON) ( ASSIGN integer )? //Наша правка (v1.18.0, P19): имя 'on' в члене перечисления
			( COMMA value+=IDENTIFIER
			  ( ASSIGN integer )?
			)*
	 RPAREN (baseType=non_generic_type_name)? //Наша правка (v1.18.0, P19): базовый тип после закрывающей скобки
)
;


array_specification

:
	| ARRAY LBRACKET ranges += subrange
	  (COMMA ranges += subrange)*
	  RBRACKET OF (string_type_declaration
	//Наша правка (v1.20.2, P25): массив указателей/ссылок
	//  (ARRAY [0..2] OF POINTER TO ModbusFB.ClientRequest)
	| pointer_specification
	| reference_specification
	| non_generic_type_name)

;
//TODO need to clarify https://infosys.beckhoff.com/english.php?content=../content/1033/tcplccontrol/html/tcplcctrl_array.htm&id=
array_initialization
:
	LBRACKET array_initial_elements
	(
		COMMA array_initial_elements
	)* COMMA? RBRACKET
;

array_initial_elements
:
	array_initial_element
	| integer LPAREN
	(
		array_initial_element
	)? RPAREN
;

array_initial_element
:
	constant
	//
	| structure_initialization
	//
	| array_initialization
	//
	| cexpr
	//
;

structure_declaration
:
	STRUCT
	(ids += name COLON tds += type_declaration SEMICOLON)*
	END_STRUCT
;

//Наша правка (v1.18.0, P16): объединения CODESYS — TYPE x : UNION ... END_UNION END_TYPE
union_declaration
:
	UNION
	(ids += name COLON tds += type_declaration SEMICOLON)*
	END_UNION
;

name : IDENTIFIER;

structure_initialization
:
	LPAREN
	(IDENT += name) ASSIGN (init += initializations)
	( COMMA (IDENT += name) ASSIGN (init += initializations))*
	RPAREN
;

string_type_declaration
:
	baseType=(STRING|WSTRING)
	( ( LBRACKET integer RBRACKET )
	| ( LPAREN integer RPAREN )
	)?
;

pointer_specification
:
	POINTER TO ( pointer_specification
	           | non_generic_type_name
	           | string_type_declaration
	           | array_specification )
;

reference_specification
:
	( REFERENCE TO | REF_TO ) ( pointer_specification
	                         | non_generic_type_name
	                         | string_type_declaration
	                         | array_specification )
;

reference_value
:
	REF LPAREN ref_to=symbolic_variable RPAREN
;

identifier_list
:
	names+=variable_names (COMMA names+=variable_names)*
;

function_declaration
:
	//Наша правка (v1.20.2, P23): спецификатор доступа (FUNCTION INTERNAL LogError)
	//  и необязательный возвращаемый тип (FUNCTION INTERNAL LogError — процедура)
	FUNCTION (access_specifier)? identifier=name
	(COLON
	( returnET=elementary_type_name	| returnID=IDENTIFIER
	  //Наша правка (v1.18.0, P18): возврат STRING(n) и POINTER TO ...
	  | string_type_declaration
	  | pointer_specification)
	)?
	var_decls
	funcBody END_FUNCTION
;

var_decls
:
	(var_decl)*
;

var_decl
:
	variable_keyword
	var_decl_inner
	END_VAR
;

var_decl_inner
:
		(identifier_list COLON td=type_declaration SEMICOLON
		//Наша правка (v1.18.1, P20): экземпляр ФБ с аргументами конструктора
		//  element_parser : lexer(csvContent, ';');
		| identifier_list COLON td=type_declaration
		  LPAREN (fbarg (COMMA fbarg)*)? RPAREN SEMICOLON
		)*
		SEMICOLON* //Наша правка (v1.18.1, P21): пустые операторы ';' в VAR-блоке
;

//Наша правка (v1.18.1, P20): аргумент конструктора экземпляра ФБ
fbarg
:
	(IDENTIFIER ASSIGN)? expression
;


variable_keyword
:
	( VAR
	| VAR_INPUT
	| VAR_OUTPUT
	| VAR_IN_OUT
	| VAR_EXTERNAL
	| VAR_GLOBAL
	| VAR_TEMP
	)
	( CONSTANT
	| RETAIN
	| NON_RETAIN
	| PERSISTENT
	)?
	(access_specifier)?
;


//endregion

access_specifier
:
	PUBLIC
	| PROTECTED
	| INTERNAL
	| PRIVATE
;

//Наша правка (v1.20.2, P22): EXTENDS с квалифицированным именем (EXTENDS CBM.Etrig)
dotted_name
:
	IDENTIFIER ( DOT IDENTIFIER )*
;

//Наша правка (v1.20.2, P22): IMPLEMENTS/EXTENDS-список с квалифицированными именами
impl_list
:
	dotted_name (COMMA dotted_name)*
;

function_block_declaration
:
	FUNCTION_BLOCK
	(FINAL | ABSTRACT)?
	identifier = IDENTIFIER
	(EXTENDS inherit=dotted_name)?
	(IMPLEMENTS interfaces=impl_list)?
	var_decls
	methods
	action*
	body
	END_FUNCTION_BLOCK
;

body :
	  sfc
	| IL_CODE ilBody /*| ladder_diagram | fb_diagram | instruction_list |*/
	| statement_list;

funcBody : /*ladder_diagram | fb_diagram | instruction_list |*/
			statement_list;

interface_declaration
:
	INTERFACE identifier=IDENTIFIER
	(EXTENDS sp=impl_list)?
	var_decls
	methods
	END_INTERFACE
;


class_declaration
:
	CLASS
	(FINAL | ABSTRACT)?
	identifier=IDENTIFIER
	(EXTENDS inherit=dotted_name)?
	(IMPLEMENTS interfaces=impl_list)?
	var_decls
	methods
	END_CLASS
;

methods: method*;
method
:
	METHOD (access_specifier)?
	(FINAL | ABSTRACT)?
	(OVERRIDE)?
	identifier=IDENTIFIER
	(COLON ( returnET=elementary_type_name
			| returnID=IDENTIFIER
			//Наша правка (v1.18.0, P18): возврат STRING(n) и POINTER TO ...
			| string_type_declaration
			| pointer_specification))?
	var_decls
	body
	END_METHOD
;

program_declaration
:
	PROGRAM identifier=IDENTIFIER
	var_decls
	action*
	body END_PROGRAM
;

global_variable_list_declaration
:
	VAR_GLOBAL (RETAIN|PERSISTENT|CONSTANT)*
		var_decl_inner
	END_VAR
;

/*
configuration_declaration

:
	CONFIGURATION name = IDENTIFIER
	(
		single_resource_declaration
		|
		(
			resource_declaration
			(
				resource_declaration
			)*
		)
	)
	(
		access_declarations
	)?
	(
	)? END_CONFIGURATION
;

resource_declaration

:
	RESOURCE IDENTIFIER ON IDENTIFIER
	(
	)? single_resource_declaration END_RESOURCE
;

single_resource_declaration
:
	(
		task_configuration SEMICOLON
	)* program_configuration SEMICOLON
	(
		program_configuration SEMICOLON
	)*
;

access_declarations
:
	VAR_ACCESS access_declaration SEMICOLON
	(
		access_declaration SEMICOLON
	)* END_VAR
;

access_declaration
:
	IDENTIFIER COLON access_path COLON non_generic_type_name
	(
		direction
	)?
;

access_path
:
	(
		IDENTIFIER DOT
	)? direct_variable
	|
	(
		IDENTIFIER DOT
	)* symbolic_variable
;

global_var_reference
:
	(
		IDENTIFIER DOT
	)? IDENTIFIER
	(
		DOT IDENTIFIER
	)?
;

program_output_reference
:
	IDENTIFIER DOT symbolic_variable
;

direction
:
	READ_WRITE
	| READ_ONLY
;

task_configuration
:
	//Наша правка (v1.20.3, P27): TASK убран из лексера — слово 'task'
	//принимается как обычный IDENTIFIER
	name1=IDENTIFIER name2=IDENTIFIER task_initialization
;

task_initialization
:
	LPAREN
	(
		SINGLE ASSIGN data_source COMMA
	)?
	(
		INTERVAL ASSIGN data_source COMMA
	)? PRIORITY ASSIGN integer RPAREN
;

data_source
:
	constant
	| global_var_reference
	| program_output_reference
	| direct_variable
;

program_configuration
:
	PROGRAM
	(
		RETAIN
		| NON_RETAIN
	)? IDENTIFIER
	(
		WITH IDENTIFIER
	)? COLON IDENTIFIER
	(
		LPAREN prog_conf_elements RPAREN
	)?
;

prog_conf_elements
:
	prog_conf_element
	(
		COMMA prog_conf_element
	)*
;

prog_conf_element
:
	fb_task
	| prog_cnxn
;

fb_task
:
	IDENTIFIER WITH IDENTIFIER
;

prog_cnxn
:
	symbolic_variable ASSIGN prog_data_source
	| symbolic_variable ARROW_RIGHT data_sink
;

prog_data_source
:
	constant
	| global_var_reference
	| direct_variable
;

data_sink
:
	global_var_reference
	| direct_variable
;

/*
instance_specific_initializations [VariableBuilder gather]
:
	VAR_CONFIG
	(
		instance_specific_init [gather] SEMICOLON
	)+ END_VAR
;*/
/*instance_specific_init [VariableBuilder gather]
:
	IDENTIFIER DOT
	(
		IDENTIFIER DOT
	)+
	(
		(
			IDENTIFIER
			(
				location
			)? COLON located_var_spec_init [gather]
		)
		|
		(
			IDENTIFIER COLON IDENTIFIER ASSIGN structure_initialization
		)
	)
;
*/

stl_list
:
	item+=stl_expression*
;

stl_expression
:
	assignment_statement
	| stl_call
	| primary_expression
;

stl_call
:
	op=primary_expression v=variable
;

expression
:
	MINUS sub = expression
	#unaryMinusExpr
	| NOT sub = expression
	#unaryNegateExpr
	| LPAREN sub=expression RPAREN
	#parenExpr
	| left = expression op = POWER right = expression
	#binaryPowerExpr
	| <assoc=right> left=expression op=(MOD	| DIV) right = expression
	#binaryModDivExpr
	| left=expression op=MULT right=expression
	#binaryMultExpr
	| left=expression op =(PLUS|MINUS) right=expression
	#binaryPlusMinusExpr
	| left=expression op=( LESS_THAN | GREATER_THAN | GREATER_EQUALS | LESS_EQUALS) right=expression
	#binaryCmpExpr
	| left=expression op=(EQUALS|NOT_EQUALS) right=expression
	#binaryEqExpr
	| left=expression op=(AND|AMPERSAND) right=expression
	#binaryAndExpr
	| left=expression op=OR right=expression
	#binaryOrExpr
	| left=expression op=XOR right=expression
	#binaryXORExpr
	//Наша правка (класс C): приписывание допустимо в условии
	//(WHILE/IF/UNTIL/аргументы вызова), как в CODESYS:
	//  WHILE (p := f()) <> 0 DO ...
	| left=variable op=ASSIGN right=expression
	#assignmentExpr
	//BASE CASE
	| primary_expression
	#primaryExpr
;

primary_expression
:
	constant
	| v=variable
	| invocation
;

invocation
:
	id=symbolic_variable LPAREN
	(
		(expression | param_assignment)
		(COMMA (expression | param_assignment))*
		(COMMA)?   //Наша правка: хвостовая запятая в вызове (CODESYS допускает)
			
		/*
		(expression (COMMA expression)*)
		| (param_assignment (COMMA param_assignment)*)
		*/
	
	)? RPAREN
;

statement_list
:
	(statement)*
;

statement :
	assignment_statement SEMICOLON
		| mult_assignment_statement SEMICOLON
		| invocation_statement SEMICOLON
		| return_statement SEMICOLON
		| jump_statement SEMICOLON
		| label_statement SEMICOLON
		| if_statement SEMICOLON?
		| case_statement SEMICOLON?
		| for_statement SEMICOLON?
		| while_statement SEMICOLON?
		| repeat_statement SEMICOLON?
		| exit_statement SEMICOLON
		| continue_statement SEMICOLON
		//Наша правка (v1.20.2, P24): обработка исключений CODESYS
		| try_statement SEMICOLON?
		| empty_statement
	;

//Наша правка (v1.20.2, P24): __TRY ... __CATCH(exc) ... __FINALLY ... __ENDTRY
//  (https://content.helpme-codesys.com/en/CODESYS Development System/
//   _cds_operator_try_catch_finally_endtry.html)
try_statement
:
	TRY statement_list
	( CATCH LPAREN id=IDENTIFIER RPAREN statement_list )?
	( FINALLY statement_list )?
	ENDTRY
;

empty_statement
:
	SEMICOLON;

jump_statement 
: 
	JMP id=IDENTIFIER;

label_statement
: 
	id=IDENTIFIER COLON
;

assignment_statement
:
	left=variable op=(ASSIGN_ATTEMPT|RASSIGN|ASSIGN|INCREAE|DECREASE) right=expression
;

mult_assignment_statement
:
	a=variable (ASSIGN items+=variable)+ ASSIGN c=expression
;

invocation_statement
:
	invocation
;


variable 
: 
	direct_variable
		| symbolic_variable
;

variable_names:
	  IDENTIFIER
	| SUPER
	| THIS
	| STEP
	| END_STEP
	| INITIAL_STEP
	| END_ACTION
	| FROM
	| END_TRANSITION
	| TRANSITION
	;

symbolic_variable :
	//x^[a,252]
	a=variable_names
	(
		(deref += CARET)+
	)?
	(
		subscript_list
		(CARET)?
	)?
	(
		DOT other=symbolic_variable
		| DOT bit_index=integer  // битовый доступ CODESYS: var.0, Temp.6
	)?
;

subscript_list:
	LBRACKET expression
	(COMMA expression)* RBRACKET
;

direct_variable
:
	DIRECT_VARIABLE_LITERAL
;

return_statement : RETURN;

param_assignment
:
	id=IDENTIFIER ARROW_RIGHT (v=variable)?
	//Наша правка (класс D): входной параметр без значения
	//(fb(in1 := , in2 := 2)) — допустимо в CODESYS;
	//значение допустимо пустым только в именованной ветке,
	//чтобы не появилось пустое совпадение для f(,,).
	| id=IDENTIFIER ASSIGN (v2=expression)?
	| expression
;

if_statement
:
	IF cond+=expression THEN thenlist+=statement_list
	(ELSEIF cond+=expression THEN thenlist+=statement_list)*
	(ELSE elselist = statement_list)?
	END_IF SEMICOLON?
;

case_statement
:
	CASE
	cond=expression OF
	(case_entry)+
	(ELSE COLON? elselist=statement_list)?
	END_CASE
;

case_entry
:
	case_condition (COMMA case_condition)*
	COLON statement_list
;

case_condition
:
	subrange
	| integer
	| cast
	| a=variable_names (DOT b+=variable_names)*
;

for_statement
:
	FOR var=IDENTIFIER ASSIGN
	begin=expression TO endPosition=expression
	(BY by = expression)?
	DO statement_list END_FOR
;

while_statement
:
	WHILE expression DO statement_list END_WHILE
;

repeat_statement
:
	REPEAT statement_list UNTIL expression END_REPEAT
;

exit_statement
:
	EXIT
;

continue_statement
:
	CONTINUE
;

 // Table 54 - 61 - Sequential Function Chart (SFC)
 sfc:  sfc_network+;
 sfc_network : init_step (step | transition /*| action */)*;
 init_step : INITIAL_STEP step_name=IDENTIFIER COLON ( action_association SEMICOLON )* END_STEP;
 step : STEP step_name=IDENTIFIER COLON? ( action_association SEMICOLON )* END_STEP;
 action_association : actionName=symbolic_variable '(' actionQualifier ? ( ',' indicatorName=IDENTIFIER )* ')';
 actionQualifier : IDENTIFIER (COMMA expression )?;
 //actionTime: TIME_LITERAL | IDENTIFIER;
 transition : TRANSITION id=IDENTIFIER? ( LPAREN PRIORITY ASSIGN INTEGER_LITERAL RPAREN)?
			  FROM from=steps TO to=steps transitionCond END_TRANSITION;
 steps : IDENTIFIER | LPAREN IDENTIFIER ( COMMA IDENTIFIER )* RPAREN;
 transitionCond : ASSIGN expression SEMICOLON /*| COLON ( FBD_Network | LD_Rung ) | ':=' IL_Simple_Inst*/;
 action : ACTION IDENTIFIER COLON? body END_ACTION;
//


ilBody : EOL? ilInstruction+ EOL?;
ilInstruction : (label=IDENTIFIER COLON)? EOL? ilInstr (EOL|EOF);

ilSInstr : ilSimple | ilExpr | ilFunctionCall | ilFormalFunctionCall ;
ilInstr  : ilSimple | ilExpr |  ilJump  | ilCall | ilFunctionCall | ilFormalFunctionCall;

ilSInstrList : (ilSInstr EOL)+;

ilSimple:             op=simple_op ilOperand?;
ilExpr:               op=exprOperator (LPAREN ilOperand? EOL ilSInstrList RPAREN | ilOperand?);
ilFunctionCall:       op=symbolic_variable (ilOperand (COMMA ilOperand)?)?;
ilFormalFunctionCall: op=symbolic_variable LPAREN EOL (il_param_assignment (',' il_param_assignment)*)? RPAREN;
ilJump:               op=jump_op label=IDENTIFIER;

ilCall:               op=call_op symbolic_variable
					  ( LPAREN EOL (il_param_assignment (',' il_param_assignment)*)? RPAREN
					  | (ilOperand (',' ilOperand)*)?
					  )
					;

ilOperand: constant | symbolic_variable;

jump_op      : IL_JMP |  IL_JMPC | IL_JMPCN;
call_op      : IL_CAL | IL_CALC | IL_CALCN;
simple_op    : IL_RET | IL_RETC | IL_RETCN | IL_LD | IL_LDN | IL_ST | IL_STN | IL_STQ |
			   IL_NOT | IL_S | IL_R | IL_S1  | IL_R1 | IL_CLK |  IL_CU | IL_CD | IL_PV | IL_IN | IL_PT;
exprOperator : AND| OR| XOR| IL_ANDN |IL_ORN |IL_XORN |IL_ADD |
			   IL_SUB | IL_MUL | IL_DIV | MOD | IL_GT | IL_GE |
			   IL_EQ | IL_LT | IL_LE | IL_NE;

il_param_assignment:
	NOT? id=IDENTIFIER ARROW_RIGHT arg=ilOperand
	| (id=IDENTIFIER ASSIGN)? target=IDENTIFIER
;
