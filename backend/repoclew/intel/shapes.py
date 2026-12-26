"""The shapes of syntax that explanations know, and small helpers to read and word them."""

from __future__ import annotations

import re

from tree_sitter import Node

LEVELS = ("beginner", "learner", "intermediate", "advanced", "deep")

LOOP = {"for_statement", "for_in_statement", "enhanced_for_statement", "foreach_statement", "for_range_loop", "for_expression", "for",
        "while_statement", "while_expression", "while", "until", "do_statement", "repeat_statement", "loop_expression", "do_while_statement",
        "repeat_while_statement"}
COND = {"if_statement", "if_expression", "if", "unless", "guard_statement", "if_modifier", "unless_modifier"}
ELIF = {"elif_clause", "elsif", "else_if_clause", "elseif_statement", "elseif_clause"}
ELSE = {"else_clause", "else", "else_statement"}
SWITCH = {"switch_statement", "match_statement", "match_expression", "when_expression", "switch_expression", "case", "case_statement",
          "expression_switch_statement", "type_switch_statement"}
CASE = {"case_clause", "switch_case", "match_arm", "when_entry", "when", "switch_section", "switch_default", "case_item", "expression_case",
        "default_case", "switch_entry", "switch_block_statement_group"}
RETURN = {"return_statement", "return_expression", "return"}
JUMP = {"jump_expression", "control_transfer_statement", "flow_control_statement"}
THROW = {"raise_statement", "throw_statement", "throw_expression"}
TRY = {"try_statement", "try_expression", "begin", "try_with_resources_statement"}
CATCH = {"except_clause", "catch_clause", "rescue", "catch_block", "except_group_clause"}
FINALLY = {"finally_clause", "finally_block", "ensure"}
WITH = {"with_statement", "using_statement", "defer_statement"}
FUNC = {"function_definition", "function_declaration", "method_definition", "method_declaration", "function_item", "method", "singleton_method",
        "constructor_declaration", "generator_function_declaration", "local_function_statement", "function_statement", "init_declaration",
        "class_method_definition"}
CLASS = {"class_definition", "class_declaration", "abstract_class_declaration", "class", "interface_declaration", "struct_item", "trait_item",
         "enum_declaration", "enum_item", "class_specifier", "struct_specifier", "object_declaration", "object_definition", "trait_definition",
         "protocol_declaration", "record_declaration", "struct_declaration", "module", "type_alias_declaration", "impl_item", "trait_declaration"}
IMPORT = {"import_statement", "import_from_statement", "import_declaration", "use_declaration", "using_directive", "preproc_include",
          "namespace_use_declaration", "import_header", "import_or_export", "import_list", "future_import_statement"}
ASSIGN = {"assignment", "assignment_expression", "assignment_statement", "variable_declarator", "lexical_declaration", "variable_declaration",
          "short_var_declaration", "let_declaration", "local_variable_declaration", "local_declaration_statement", "property_declaration",
          "declaration", "var_declaration", "val_definition", "var_definition", "variable_assignment", "init_declarator", "const_declaration",
          "initialized_variable_definition", "declaration_command"}
AUG = {"augmented_assignment", "augmented_assignment_expression", "compound_assignment_expr", "operator_assignment"}
UPDATE = {"update_expression", "inc_statement", "dec_statement", "postfix_unary_expression", "postfix_expression"}
CALL = {"call", "call_expression", "method_invocation", "invocation_expression", "function_call_expression", "member_call_expression",
        "scoped_call_expression", "function_call", "command", "macro_invocation", "nullsafe_member_call_expression"}
NEW = {"new_expression", "object_creation_expression", "instance_expression"}
WRAP = {"expression_statement", "decorated_definition", "export_statement", "statement", "type_declaration", "pipeline", "pipeline_chain"}
BODY = {"block", "statement_block", "compound_statement", "body_statement", "statement_list", "statements", "class_body", "declaration_list",
        "function_body", "do_group", "control_structure_body", "template_body", "braced_expression", "script_block", "script_block_body",
        "field_declaration_list", "then", "do", "do_block", "else_clause", "switch_body", "switch_block", "match_block",
        "interface_body", "object_type", "enum_class_body", "constructor_body", "then_block", "chunk", "module", "program", "source_file",
        "translation_unit", "compilation_unit"}
COMMENT = {"comment", "line_comment", "block_comment", "multiline_comment", "php_tag"}
SKIP_READS = {"self", "this", "cls", "True", "False", "None", "null", "undefined", "true", "false", "nil", "let", "const", "var"}
THROWS = {"python", "javascript", "jsx", "typescript", "tsx", "java", "csharp", "kotlin", "php", "ruby", "scala", "dart"}


def code(s: str, limit: int = 60) -> str:
    s = re.sub(r"\s+", " ", re.sub(r"\s*\n\s*(\.|->|\?\.)(?=\w)", r"\1", s) if "\n" in s else s).strip().replace("`", "'")
    return f"`{s if len(s) <= limit else s[:limit - 1] + '…'}`"


def join(parts: list[str], last: str = "and") -> str:
    parts = [p for p in parts if p]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + f" {last} " + parts[-1] if parts else ""


def sentence(s: str) -> str:
    s = s.strip()
    return s if not s else (s[0].upper() + s[1:]) + ("" if s[-1] in ".!?:" else ".")


def fld(n: Node, *names: str) -> Node | None:
    for name in names:
        c = n.child_by_field_name(name)
        if c is not None:
            return c
    return None


def first_line(n: Node) -> int:
    return n.start_point[0] + 1


def last_line(n: Node) -> int:
    return n.end_point[0] + (0 if n.end_point[1] == 0 and n.end_point[0] > n.start_point[0] else 1)
