"""A small calculator. It reads the text itself; nothing is ever run as code."""
import math
import re

MAX_LENGTH = 200
MAX_BITS = 4096

_TOKEN = re.compile(
    r"\s*(?:(?P<num>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"|(?P<name>[A-Za-z]+|π)"
    r"|(?P<op>\*\*|[-+*/^%!(),×÷·−]))"
)
_SAME = {"**": "^", "×": "*", "·": "*", "÷": "/", "−": "-"}
_CONSTANTS = {"pi": math.pi, "π": math.pi, "e": math.e, "tau": math.tau}


def _tidy(value):
    return 0.0 if abs(value) < 1e-12 else value


_FUNCTIONS = {
    "sqrt": math.sqrt, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil,
    "exp": math.exp, "ln": math.log, "log": math.log10, "log2": math.log2,
    # angles are in degrees, like a pocket calculator
    "sin": lambda x: _tidy(math.sin(math.radians(x))),
    "cos": lambda x: _tidy(math.cos(math.radians(x))),
    "tan": lambda x: _tidy(math.tan(math.radians(x))),
    "asin": lambda x: math.degrees(math.asin(x)),
    "acos": lambda x: math.degrees(math.acos(x)),
    "atan": lambda x: math.degrees(math.atan(x)),
    "min": min, "max": max,
}


class CalcError(ValueError):
    pass


def _tokens(text):
    out, pos = [], 0
    text = re.sub(r"\blog2\b", "logtwo", text.rstrip())
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise CalcError("not a calculation")
        pos = m.end()
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "op":
            value = _SAME.get(value, value)
        elif kind == "name":
            value = "log2" if value == "logtwo" else value.lower()
        out.append((kind, value))
    # "3x4" and "3 x 4" mean times
    for i in range(1, len(out) - 1):
        if out[i] == ("name", "x") and (out[i - 1][0] == "num" or out[i - 1][1] == ")") \
                and (out[i + 1][0] == "num" or out[i + 1][1] == "("):
            out[i] = ("op", "*")
    return out


def _power(base, exponent):
    if isinstance(base, int) and isinstance(exponent, int) and exponent >= 0:
        if abs(base) > 1 and exponent * abs(base).bit_length() > MAX_BITS:
            raise CalcError("the number is too large")
        return base ** exponent
    result = float(base) ** float(exponent)
    if isinstance(result, complex):
        raise CalcError("that has no real answer")
    return result


class _Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else (None, None)

    def take(self):
        token = self.peek()
        self.pos += 1
        return token

    def accept(self, *values):
        if self.peek()[1] in values:
            return self.take()[1]
        return None

    def expression(self):
        value, _ = self.term()
        while True:
            op = self.accept("+", "-")
            if not op:
                return value
            right, percent = self.term()
            if percent:  # "200 + 10%" adds a tenth of 200
                right = value * right
            value = value + right if op == "+" else value - right

    def term(self):
        value, percent = self.factor()
        while True:
            kind, token = self.peek()
            if token in ("*", "/", "mod", "of", "%"):
                self.take()
                right, _ = self.factor()
                if token in ("*", "of"):
                    value = value * right
                    if isinstance(value, int) and value.bit_length() > MAX_BITS:
                        raise CalcError("the number is too large")
                elif token == "/":
                    value = value / right
                else:
                    value = value % right
            elif token == "(" or (kind == "name" and (token in _FUNCTIONS or token in _CONSTANTS)):
                right, _ = self.factor()  # "2(3+1)", "2 pi"
                value = value * right
            else:
                return value, percent
            percent = False

    def factor(self):
        op = self.accept("-", "+")
        if op:
            value, percent = self.factor()
            return (-value if op == "-" else value), percent
        value, percent = self.postfix()
        if self.accept("^"):
            exponent, _ = self.factor()
            return _power(value, exponent), False
        return value, percent

    def postfix(self):
        value, percent = self.primary(), False
        while True:
            if self.accept("!"):
                if value != int(value) or not 0 <= value <= 170:
                    raise CalcError("factorial works for whole numbers up to 170")
                value = math.factorial(int(value))
            elif self.peek()[1] == "%" and not self._value_follows():
                self.take()
                value, percent = value / 100, True
            else:
                return value, percent

    def _value_follows(self):
        """After a '%': is it "10 % 3" (remainder) rather than "10% of 30"?"""
        if self.pos + 1 >= len(self.tokens):
            return False
        kind, token = self.tokens[self.pos + 1]
        return kind == "num" or token == "(" or token in _CONSTANTS or token in _FUNCTIONS

    def primary(self):
        kind, token = self.take()
        if kind == "num":
            if "." in token or "e" in token or "E" in token:
                return float(token)
            return int(token)
        if token == "(":
            value = self.expression()
            self.close()
            return value
        if kind == "name" and token in _CONSTANTS:
            return _CONSTANTS[token]
        if kind == "name" and token in _FUNCTIONS:
            if not self.accept("("):
                raise CalcError("a function needs brackets")
            args = [self.expression()]
            while self.accept(","):
                args.append(self.expression())
            self.close()
            if token in ("min", "max"):
                return _FUNCTIONS[token](args)
            if token == "round" and len(args) == 2:
                return round(args[0], max(-20, min(20, int(args[1]))))
            if len(args) != 1:
                raise CalcError("too many values")
            return _FUNCTIONS[token](args[0])
        raise CalcError("not a calculation")

    def close(self):
        # the closing bracket may still be missing while typing
        if not self.accept(")") and self.pos < len(self.tokens):
            raise CalcError("not a calculation")


def evaluate(text):
    if len(text) > MAX_LENGTH:
        raise CalcError("too long")
    try:
        parser = _Parser(_tokens(text))
        value = parser.expression()
        if parser.pos < len(parser.tokens):
            raise CalcError("not a calculation")
        if isinstance(value, float) and not math.isfinite(value):
            raise CalcError("the number is too large")
        return value
    except ZeroDivisionError:
        raise CalcError("cannot divide by zero") from None
    except OverflowError:
        raise CalcError("the number is too large") from None
    except (RecursionError, TypeError):
        raise CalcError("not a calculation") from None
    except CalcError:
        raise
    except ValueError:
        raise CalcError("that has no answer") from None


def format_number(value):
    if isinstance(value, int):
        if abs(value) < 10 ** 16:
            return str(value)
        try:
            return format(float(value), ".12g")
        except OverflowError:
            raise CalcError("the number is too large") from None
    if value == 0:
        return "0"
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return format(value, ".12g")


def calculate(query):
    """(answer, None), (None, problem) or (None, None) when it is not a sum."""
    text = query.strip()
    forced = text.startswith("=")
    text = text.lstrip("=").rstrip("=").strip()
    if not text:
        return None, None
    if not forced:
        if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}-\d{4}", text):
            return None, None  # a date
        has_value = re.search(r"\d|\bpi\b|π", text)
        has_operation = re.search(r"[+\-*/^%!×÷·−]|\(|\d\s*x\s*\d|\bmod\b|\bof\b", text)
        if not (has_value and has_operation):
            return None, None
    try:
        return format_number(evaluate(text)), None
    except CalcError as error:
        message = str(error)
        # half-typed sums stay quiet; real problems are explained
        if forced or message not in ("not a calculation", "too long"):
            return None, message
        return None, None
