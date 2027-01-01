"""
Clusterfuss, by Mark Steere (July 2023).  https://marksteeregames.com
Implemented by Kai Chen and Matthew Lee.

Two players, Blue and Red, on a rows x cols board initially filled with
checkers in a checkerboard pattern.  On an odd x odd board the centre square is
left empty, so both sides start with the same number of checkers.  Blue moves
first.  (The colours are only names; the first player is Blue to match
GamesmanUni, which always draws player 1 in blue.)

MOVES        Every move is an orthogonal king capture: you move one of your own
             checkers one square up/down/left/right onto an occupied square,
             removing the checker that was there.  The captured checker may be
             friendly or enemy.  A move therefore always removes exactly one
             checker from the board (plus any enemy-only groups detached by it).

GROUPS       A group is a set of checkers (of either colour) connected
             orthogonally.  Diagonal adjacency is irrelevant.

RESTRICTION  A move is legal only if, afterwards, exactly one group contains
             checkers of the mover's colour.

REMOVAL      Any group detached by the move that contains only enemy checkers is
             immediately removed from the board, ending the turn.  Combined with
             the restriction above, exactly one group is left on the board at the
             end of every turn.

PASSING      Passing is not allowed, but a player with no legal move has their
             turn skipped.  The skip is modelled as a move, written '-'.

OBJECT       Remove all enemy checkers from the board.

MISERE       Every board size also has a misère ("reverse") variant, id
             '<rows>x<cols>-misere'.  Moves, board and start position are
             identical; only the ending flips: the side to move that has no
             checkers left WINS.  So in misère you are trying to get all of
             your own checkers captured.


STRING FORMATS
    Position (Readable)  side to move, then the board in row-major order from
                         the top-left square:  'x' Blue, 'o' Red, '-' empty.
                         e.g. 4x4 start -> 'xxoxooxoxxoxooxox'
    Move                 source square + direction, e.g. 'c4u'.  Squares are
                         named chess-style: file letter a.. left to right, rank
                         number 1.. bottom to top.  Directions are udlr
                         (u up, d down, l left, r right).  A skip is '-'.
    AUTOGUI              position '1_' (Blue to move) or '2_' (Red) + cells;
                         move 'M_<source index>_<target index>_x'.  A skip is
                         the pass-turn button 'A_P_<2 * n_cells>_-', whose
                         centre sits below the board after the cell centres
                         and the selection layer's (see AUTOGUI selection).

    Two-click moves (half moves, used by the web UI only):
    Selected position    Readable position + '_' + the selected square, e.g.
                         'xxoxo_a2'.
    AUTOGUI selection    every AUTOGUI position has a second layer of n_cells
                         characters after the cells: 's' over the selected
                         checker, '-' elsewhere.  The checker itself stays
                         'x'/'o', so GamesmanUni's simpleSlides animation still
                         slides it when the capture is played.  The AUTOGUI
                         theme repeats the cell centres for this layer.
    Select               Readable: the square, e.g. 'a2'.  AUTOGUI: a circle
                         button 'A_-_<index>_-' on the square.
    Second click         an ordinary capture 'M_<source>_<target>_x' from the
                         selected checker; these are the only buttons once a
                         checker is selected.  To pick another checker, undo
                         the selection, as in GamesmanClassic's multipart moves.


DATA REPRESENTATION
    Cell         EMPTY = 0, BLUE = 1, RED = 2.

    Board        A flat list of length rows * cols in row-major order, index 0
                 at the top-left.  Row numbers grow downward, so index 0 is
                 square a4 on 4x4 (not a1):

                     index            square name
                      0  1  2  3      a4 b4 c4 d4
                      4  5  6  7      a3 b3 c3 d3
                      8  9 10 11      a2 b2 c2 d2
                     12 13 14 15      a1 b1 c1 d1

                 get_coord(i) = (i // cols, i % cols);  get_index(r, c) =
                 r * cols + c;  square_name gives file 'a' + col, rank
                 rows - row.

    Direction    UP = 0, RIGHT = 1, DOWN = 2, LEFT = 3 (clockwise).  One step
                 changes the index by -cols, +1, +cols, -1 respectively.  The
                 string letters are UP 'u', RIGHT 'r', DOWN 'd', LEFT 'l'.  `step`
                 does no bounds checking, so directions always come from
                 `neighbors`, which drops off-board ones.

    Move         (source index << 2) | direction: the low two bits hold the
                 direction, the rest the source square.  On 2x2, a2r (index 0,
                 RIGHT) is 0b1 = 1 and b1l (index 3, LEFT) is 0b1111 = 15.  A
                 skip is n_cells << 2, whose source index is off the board, so it
                 cannot collide with a capture.

    Position     (board as a base-3 number << 1) | side to move, where cell i
                 has weight 3**i and the low bit is 0 for Blue, 1 for Red.  The
                 2x2 start [BLUE, RED, RED, BLUE] with Blue to move is
                 (1 + 2*3 + 2*9 + 1*27) << 1 | 0 = 104.  The encoding space is
                 2 * 3**n_cells, but only a small fraction is reachable (about
                 520k positions on 4x4).

    Selection    A selected position adds (selected index + 1) * 2 * 3**n_cells
                 on top of the position, so it sits above the whole encoding
                 space and `hash_ext` (position % 2 * 3**n_cells) strips it off.
                 The solver never sees a selection; the database only stores
                 plain positions.

    Symmetry     On the variants in `symmetric_variants` the database keeps one
                 position per symmetry class: a board's rotations and
                 reflections (8 on a square board) have the same value and
                 remoteness.  `hash_ext` maps a position to the member of its
                 class with the smallest bitboard key  blue | red << n_cells,
                 where bit i is cell i.  Only database keys change; positions
                 in play are never rotated.

    Half move    Select square i is ((n_cells + 1) << 2) + i, above every
                 capture and the skip.
"""

import os
import sys
from enum import IntEnum
from models import Game, Value, StringMode
from typing import Optional

# --- cell contents ----------------------------------------------------------
# One base-3 digit per cell in the position hash; BLUE and RED double as the
# side-to-move values.  See DATA REPRESENTATION above.
EMPTY, BLUE, RED = 0, 1, 2

_CELL_TO_CHAR = {EMPTY: '-', BLUE: 'x', RED: 'o'}
_CHAR_TO_CELL = {'-': EMPTY, 'x': BLUE, 'o': RED}

# --- move encoding ----------------------------------------------------------
# A move is  (source_index << 2) | direction,  where direction is one of the
# values below, numbered clockwise.  Index delta per step: UP -cols, RIGHT +1,
# DOWN +cols, LEFT -1.
class Direction(IntEnum):
    UP = 0b00
    RIGHT = 0b01
    DOWN = 0b10
    LEFT = 0b11


# Short aliases.  `match` needs the dotted Direction.X form in its cases, since a
# bare name there would capture instead of compare.
UP, RIGHT, DOWN, LEFT = (Direction.UP, Direction.RIGHT,
                         Direction.DOWN, Direction.LEFT)
# Move strings use the letters u/r/d/l.
_DIR_TO_CHAR: dict[int, str] = {UP: 'u', RIGHT: 'r', DOWN: 'd', LEFT: 'l'}

SKIP_STRING = '-'


def _paint(text: str, code: str, use_color: bool) -> str:
    """
    Wraps `text` in the ANSI SGR escape `code` (e.g. '1;94' bold bright blue)
    when `use_color` is set; otherwise returns `text` unchanged.
    """
    return f'\033[{code}m{text}\033[0m' if use_color else text


def _flip(value: Value) -> Value:
    """
    Converts a child position's value (for the side to move there) into the
    value of the move that reaches it (for the mover).
    """
    return {Value.Win: Value.Loss, Value.Loss: Value.Win}.get(value, value)


def _child_preference(child: tuple[int, Value]) -> tuple[int, int]:
    """
    Sort key for (remoteness, value) children, best for the mover first: a
    quick Loss for the opponent, then a quick Tie, then Draw, then the slowest
    Win for the opponent.
    """
    (remoteness, value) = child
    match value:
        case Value.Loss: return (0, remoteness)
        case Value.Tie: return (1, remoteness)
        case Value.Draw: return (2, 0)
        case _: return (3, -remoteness)


class Clusterfuss(Game):
    id = 'clusterfuss'
    # 3x3 and 5x5 leave their centre empty so both players start with the same
    # number of checkers.  6x6 is not listed here; it is too large to solve.
    # Each board size also has a misère variant, '<size>-misere'; see MISERE.
    sizes = ["2x2", "2x3", "3x3", "4x4", "4x5", "5x5"]
    variants = sizes + [f"{size}-misere" for size in sizes]
    # Stored one position per symmetry class (see Symmetry above), which cuts
    # 5x5's 265M reachable positions to 33M.  Even so, solving 5x5 with the
    # Python solver takes a very long time.
    symmetric_variants = ["5x5", "5x5-misere"]
    n_players = 2
    # Every capture removes at least one checker, so no position can repeat.
    cyclic = False
    uses_half_moves = True

    def __init__(self, variant_id: str):
        if variant_id not in Clusterfuss.variants:
            raise ValueError("Variant not defined")
        self._variant_id = variant_id
        (size, _, mode) = variant_id.partition('-')
        self._misere = mode == 'misere'
        self._rows = int(size.split('x')[0])
        self._cols = int(size.split('x')[1])
        self._n_cells = self._rows * self._cols
        # Sentinel move for a skipped turn.  Its source index is out of range of
        # any real square, so it can never collide with an encoded capture.
        self._skip_move = self._n_cells << 2
        # Two-click (half move) encodings; see Selection and Half move above.
        self._select_base = 2 * 3 ** self._n_cells
        self._select_move_base = (self._n_cells + 1) << 2
        # Symmetry: where each transform sends each cell; just the identity
        # unless this variant's database is reduced by symmetry.
        self._symmetries = [list(range(self._n_cells))]
        if variant_id in Clusterfuss.symmetric_variants:
            self._symmetries = self.symmetries()

    # ------------------------------------------------------------------
    # Game interface
    # ------------------------------------------------------------------
    def start(self) -> int:
        """
        Returns the starting position of the game: the start board with Blue to
        move.
        """
        return self.hash(self.start_board(), BLUE)

    def generate_moves(self, position: int) -> list[int]:
        (board, player) = self.unhash(position)
        if player not in board:
            return []
        own_groups = [group for group in self.groups(board)
                      if any(board[i] == player for i in group)]
        # A capture stays inside its own group, so if two groups hold the
        # mover's checkers, both still do after any move: nothing is legal.
        if len(own_groups) != 1:
            return [self._skip_move]
        (pre, pieces) = self.removal_pieces(board, player, own_groups[0][0])
        moves = []
        for index in range(self._n_cells):
            if board[index] != player:
                continue
            parts = pieces[index]
            own_parts = [part for part in parts if part[2] > 0]
            if len(own_parts) > 1:
                continue
            for (dir, target) in self.neighbors(index):
                if board[target] == EMPTY:
                    continue
                # The capturing checker lands in target's piece, so the move is
                # legal unless some other piece still holds a mover's checker.
                home = next(part for part in parts
                            if part[0] <= pre[target] < part[1])
                if not own_parts or own_parts[0] == home:
                    moves.append((index << 2) | dir)
        return moves if moves else [self._skip_move]

    def do_move(self, position: int, move: int) -> int:
        """
        Returns the position after `move`: the capture, then removal of any
        enemy-only groups, then the turn passes.  A skip only passes the turn.
        """
        (board, player) = self.unhash(position)
        if move != self._skip_move:
            (index, dir) = self.decode_move(move)
            board[self.step(index, dir)] = player
            board[index] = EMPTY
            board = self.remove_enemy_only_groups(board, player)
        return self.hash(board, self.opponent(player))

    def primitive(self, position: int) -> Optional[Value]:
        """
        The side to move loses once all of its checkers are gone; in misère it
        wins instead.
        """
        (board, player) = self.unhash(position)
        if player not in board:
            return Value.Win if self._misere else Value.Loss
        return None

    def to_string(self, position: int, mode: StringMode) -> str:
        """
        Returns a string representation of the position based on the given mode.
        """
        (board, turn) = self.unhash(position)
        if mode == StringMode.TUI:
            return self.board_to_tui(board, turn)
        selected = self.selection(position)
        chars = [_CELL_TO_CHAR[cell] for cell in board]
        if mode == StringMode.AUTOGUI:
            # Selection layer; see AUTOGUI selection above.
            marks = ['-'] * self._n_cells
            if selected is not None:
                marks[selected] = 's'
            return ('1_' if turn == BLUE else '2_') + ''.join(chars + marks)
        suffix = '' if selected is None else '_' + self.square_name(selected)
        return _CELL_TO_CHAR[turn] + ''.join(chars) + suffix

    def from_string(self, strposition: str) -> int:
        """
        Returns the position from a string representation of the position.
        Input string is StringMode.Readable: the side to move followed by one
        character per cell, row-major from the top-left square, optionally
        followed by '_' and the selected square.
        """
        (strposition, _, selected) = strposition.partition('_')
        if len(strposition) != self._n_cells + 1:
            raise ValueError("Position string has the wrong length")
        turn = _CHAR_TO_CELL[strposition[0]]
        if turn == EMPTY:
            raise ValueError("Position string has no side to move")
        board = [_CHAR_TO_CELL[c] for c in strposition[1:]]
        position = self.hash(board, turn)
        if selected:
            position += (self.square_index(selected) + 1) * self._select_base
        return position

    def move_to_string(self, move: int, mode: StringMode) -> str:
        """
        Returns a string representation of the move based on the given mode.
        """
        if move == self._skip_move:
            if mode == StringMode.AUTOGUI:
                return f'A_P_{2 * self._n_cells}_-'
            return SKIP_STRING
        if move >= self._select_move_base:
            index = move - self._select_move_base
            if mode == StringMode.AUTOGUI:
                return f'A_-_{index}_-'
            return self.square_name(index)
        (index, dir) = self.decode_move(move)
        if mode == StringMode.AUTOGUI:
            return f'M_{index}_{self.step(index, dir)}_x'
        return self.square_name(index) + _DIR_TO_CHAR[dir]

    # ------------------------------------------------------------------
    # Two-click moves (half moves) for the web UI
    # ------------------------------------------------------------------
    def hash_ext(self, position: int) -> int:
        """
        Returns the database key of `position`: the selection dropped and, on a
        symmetric variant, the board replaced by its symmetry class's
        representative (see Symmetry above).
        """
        position %= self._select_base
        if len(self._symmetries) == 1:
            return position
        (board, turn) = self.unhash(position)
        best = None
        for perm in self._symmetries:
            image = [EMPTY] * self._n_cells
            for (i, cell) in enumerate(board):
                image[perm[i]] = cell
            key = sum(1 << (i + self._n_cells * (cell - 1))
                      for (i, cell) in enumerate(image) if cell != EMPTY)
            if best is None or key < best[0]:
                best = (key, image)
        return self.hash(best[1], turn)

    def selection(self, position: int) -> Optional[int]:
        """
        Returns the index of the selected checker, or None if none is selected.
        """
        selected = position // self._select_base
        return selected - 1 if selected else None

    def generate_half_moves(self, position: int) -> list[int]:
        """
        Returns the buttons the web UI shows.  With nothing selected: select
        any checker that has a legal capture.  With a checker selected: only
        its captures.  A skip is shown as-is.
        """
        moves = self.generate_moves(position)
        if moves == [self._skip_move]:
            return moves
        selected = self.selection(position)
        if selected is not None:
            return [move for move in moves if move >> 2 == selected]
        return [self._select_move_base + index
                for index in sorted({move >> 2 for move in moves})]

    def do_half_move(self, position: int, move: int,
                     move_dict: dict[int, tuple[int, Value]]):
        """
        Returns (new position, move value, remoteness, position value) for the
        server, or four Nones if the move leads nowhere solved.  `move_dict`
        maps each full move to its child's (remoteness, value).

        A capture or skip reports its child as usual.  A select keeps the same
        side to move, so it reports the best child still reachable from the
        selected checker, as if the mover played it next.
        """
        if move < self._select_move_base:
            if move not in move_dict:
                return (None, None, None, None)
            (remoteness, value) = move_dict[move]
            return (self.do_move(position, move), _flip(value), remoteness, value)
        index = move - self._select_move_base
        children = [child for (full_move, child) in move_dict.items()
                    if full_move >> 2 == index]
        new_position = position % self._select_base + (index + 1) * self._select_base
        if not children:
            return (None, None, None, None)
        (remoteness, value) = min(children, key=_child_preference)
        return (new_position, _flip(value), remoteness, value)

    # ------------------------------------------------------------------
    # Rules helpers (core logic)
    # ------------------------------------------------------------------
    def removal_pieces(self, board: list[int], player: int,
                       root: int) -> tuple[list[int], dict[int, list[tuple[int, int, int]]]]:
        """
        Uses Tarjan's articulation-point DFS over the group containing `root`.
        One clock ticks on both entering and leaving a cell, so pre[i] and
        post[i] are cell i's pre and post numbers, and u lies in w's subtree
        exactly when pre[w] <= pre[u] < post[w].
        Returns (pre, pieces):  pieces[i] lists the pieces the group splits into
        when checker i is removed, each as (first, end, own): the cells whose
        pre number lies in [first, end), and how many of them are `player`'s.
        The piece still attached to i's DFS parent comes last with the range
        covering the whole group, so the first range containing a cell names
        that cell's piece.
        A capture leaves its source square empty and its target occupied, so
        legality only depends on how the group falls apart without the source.
        """
        pre = [-1] * self._n_cells
        post = [-1] * self._n_cells
        low = [0] * self._n_cells
        own = [0] * self._n_cells
        splits = {}
        clock = 0

        def visit(v: int, parent: Optional[int]) -> None:
            nonlocal clock
            pre[v] = low[v] = clock
            clock += 1
            own[v] = int(board[v] == player)
            cut_off, joined = [], 0
            for (_, w) in self.neighbors(v):
                if board[w] == EMPTY or w == parent:
                    continue
                if pre[w] == -1:
                    visit(w, v)
                    own[v] += own[w]
                    low[v] = min(low[v], low[w])
                    # w's subtree breaks off from v's parent unless a back edge
                    # from it climbs above v.  The root has no parent side, so
                    # each of its subtrees is its own piece.
                    if parent is None or low[w] >= pre[v]:
                        cut_off.append((pre[w], post[w], own[w]))
                    else:
                        joined += own[w]
                else:
                    low[v] = min(low[v], pre[w])
            post[v] = clock
            clock += 1
            splits[v] = (cut_off, joined, parent is None)

        visit(root, None)
        pieces = {}
        for (v, (cut_off, joined, is_root)) in splits.items():
            pieces[v] = cut_off
            if not is_root:
                rest = own[root] - own[v] + joined
                pieces[v] = cut_off + [(0, post[root] + 1, rest)]
        return (pre, pieces)

    def remove_enemy_only_groups(self, board: list[int], player: int) -> list[int]:
        """
        Returns a copy of `board` with every group that contains no checker of
        `player` cleared, as required by ENEMY-ONLY GROUP REMOVAL.
        """
        board = board[:]
        for group in self.groups(board):
            if not any(board[i] == player for i in group):
                for i in group:
                    board[i] = EMPTY
        return board

    # ------------------------------------------------------------------
    # Board utilities
    # ------------------------------------------------------------------
    def groups(self, board: list[int]) -> list[list[int]]:
        """
        Uses DFS.
        Returns the connected groups of `board` as lists of cell indices.
        Checkers of either colour connect; only orthogonal adjacency counts.
        """
        seen = [False] * self._n_cells
        groups = []
        for start in range(self._n_cells):
            if board[start] == EMPTY or seen[start]:
                continue
            seen[start] = True
            group = [start]
            frontier = [start]
            while frontier:
                index = frontier.pop()
                for (_, neighbor) in self.neighbors(index):
                    if board[neighbor] != EMPTY and not seen[neighbor]:
                        seen[neighbor] = True
                        group.append(neighbor)
                        frontier.append(neighbor)
            groups.append(group)
        return groups

    def neighbors(self, index: int) -> list[tuple[int, int]]:
        """
        Returns the (direction, index) pairs orthogonally adjacent to `index`.
        """
        (row, col) = self.get_coord(index)
        result = []
        if row > 0:
            result.append((UP, index - self._cols))
        if col < self._cols - 1:
            result.append((RIGHT, index + 1))
        if row < self._rows - 1:
            result.append((DOWN, index + self._cols))
        if col > 0:
            result.append((LEFT, index - 1))
        return result

    def step(self, index: int, dir: int) -> int:
        """
        Returns the index one square from `index` in `dir`.  Assumes the step
        stays on the board; callers get their directions from `neighbors`.
        Raises ValueError if `dir` is not a direction.
        """
        match dir:
            case Direction.UP:
                return index - self._cols
            case Direction.RIGHT:
                return index + 1
            case Direction.DOWN:
                return index + self._cols
            case Direction.LEFT:
                return index - 1
            case _:
                raise ValueError(f"Invalid direction: {dir}")

    def start_board(self) -> list[int]:
        """
        Returns the start board: a checkerboard with Blue on every square where
        (row + col) is even, and on an odd board the centre square left empty
        so both sides have the same number of checkers.
        """
        board = [
            BLUE if (r + c) % 2 == 0 else RED
            for r in range(self._rows)
            for c in range(self._cols)
        ]
        if self._n_cells % 2 == 1:
            board[self._n_cells // 2] = EMPTY
        return board

    def symmetries(self) -> list[list[int]]:
        """
        Returns the board's rotations and reflections, each as a list giving
        where it sends every cell index: 4 on a rectangle, 8 on a square.
        """
        (R, C) = (self._rows - 1, self._cols - 1)
        maps = [lambda r, c: (r, c), lambda r, c: (r, C - c),
                lambda r, c: (R - r, c), lambda r, c: (R - r, C - c)]
        if R == C:
            maps += [lambda r, c: (c, r), lambda r, c: (C - c, R - r),
                     lambda r, c: (c, R - r), lambda r, c: (C - c, r)]
        return [[self.get_index(*f(*self.get_coord(i))) for i in range(self._n_cells)]
                for f in maps]

    def opponent(self, player: int) -> int:
        return RED if player == BLUE else BLUE

    def square_name(self, index: int) -> str:
        """
        Returns the chess-style name of a cell index: file letter a.. from the
        left, rank number 1.. from the bottom.  Index 0 is the top-left square,
        so rank counts down from `self._rows`.
        """
        (row, col) = self.get_coord(index)
        return f'{chr(ord("a") + col)}{self._rows - row}'

    def square_index(self, name: str) -> int:
        """
        Inverse of `square_name`: returns the cell index of a square like 'a2'.
        """
        col = ord(name[0]) - ord('a')
        row = self._rows - int(name[1:])
        if not (0 <= row < self._rows and 0 <= col < self._cols):
            raise ValueError(f"No square named {name}")
        return self.get_index(row, col)

    def board_to_tui(self, board: list[int], turn: int) -> str:
        """
        Returns the human-facing board drawing used by the TUI: a box-drawn
        grid with file letters and rank numbers, Blue as a filled disc and Red
        as a hollow one.

        Degrades on weaker terminals instead of breaking:
          - If stdout's encoding cannot represent the Unicode glyphs (e.g. a
            cp1252 Windows console or a redirected file), the board is drawn
            in plain ASCII: +---+ borders, Blue 'X', Red 'O'.
          - Colour is added only when stdout is a terminal, NO_COLOR is unset
            and TERM is not 'dumb'.  On Windows, ANSI handling is switched on
            in the console first; if that fails (pre-Windows 10), no colour.
        The shapes alone always tell the sides apart.
        """
        unicode_glyphs = '┌┬┐├┼┤└┴┘─│●○▶'
        try:
            unicode_glyphs.encode(sys.stdout.encoding or 'ascii')
            fancy = True
        except (UnicodeEncodeError, LookupError):
            fancy = False

        use_color = (sys.stdout.isatty()
                     and 'NO_COLOR' not in os.environ
                     and os.environ.get('TERM') != 'dumb')
        if use_color and sys.platform == 'win32':
            # Turn on ENABLE_VIRTUAL_TERMINAL_PROCESSING (0x0004) for stdout
            # (handle -11) so the console interprets escape codes.
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                handle = kernel32.GetStdHandle(-11)
                mode = ctypes.c_ulong()
                use_color = bool(kernel32.GetConsoleMode(handle, ctypes.byref(mode))
                                 and kernel32.SetConsoleMode(handle, mode.value | 0x0004))
            except Exception:
                use_color = False

        if fancy:
            (blue, red, arrow) = ('●', '○', '▶')
            (h, v) = ('─', '│')
            (top, middle, bottom) = (('┌', '┬', '┐'),
                                     ('├', '┼', '┤'),
                                     ('└', '┴', '┘'))
        else:
            (blue, red, arrow) = ('X', 'O', '>')
            (h, v) = ('-', '|')
            top = middle = bottom = ('+', '+', '+')

        glyph = {EMPTY: ' ',
                 BLUE: _paint(blue, '1;94', use_color),
                 RED: _paint(red, '1;91', use_color)}
        name = {BLUE: _paint(f'{blue} Blue', '1;94', use_color),
                RED: _paint(f'{red} Red', '1;91', use_color)}

        width = len(str(self._rows))
        pad = ' ' * width

        def rule(corners):
            (left, mid, right) = corners
            return f'{pad} {left}' + mid.join(h * 3 for _ in range(self._cols)) + right

        lines = [rule(top)]
        for r in range(self._rows):
            cells = f' {v} '.join(glyph[board[self.get_index(r, c)]]
                                  for c in range(self._cols))
            lines.append(f'{self._rows - r:>{width}} {v} {cells} {v}')
            lines.append(rule(middle if r < self._rows - 1 else bottom))
        lines.append(f'{pad}   ' + '   '.join(chr(ord('a') + c) for c in range(self._cols)))
        lines.append('')
        lines.append(f'{pad} {name[BLUE]} {board.count(BLUE)}   '
                     f'{name[RED]} {board.count(RED)}   {arrow} {name[turn]} to move')
        return '\n'.join(lines)

    # ------------------------------------------------------------------
    # Encoding
    # ------------------------------------------------------------------
    def hash(self, board: list[int], turn: int) -> int:
        """
        Packs the board and the side to move into a single integer, one-to-one.

        Idea: an integer can hold a row of digits, just as 352 holds 3, 5, 2
        (3*10**2 + 5*10**1 + 2*10**0).  Each cell has exactly three states
        (EMPTY 0, BLUE 1, RED 2), so we treat each cell as one base-3 digit,
        with cell i weighted 3**i:

            board value = board[0]*3**0 + board[1]*3**1 + ... + board[n-1]*3**(n-1)

        Base-3 representations are unique, so different boards give different
        values.  The side to move then goes in one extra base-2 digit at the
        very bottom, making the result a mixed-radix number:

            hash = board value * 2 + (0 if Blue to move else 1)

        so an even hash means Blue to move, an odd one Red.  `<< 1` and `|` are
        just `* 2` and `+`.  Note the integer itself has no base; base 3 and
        base 2 are only the two ways the code reads its digits.

        Example, 2x2 start, board [BLUE, RED, RED, BLUE], Blue to move:
            board value = 1*1 + 2*3 + 2*9 + 1*27 = 52   (base 3: 1221)
            hash        = 52 * 2 + 0            = 104
        """
        # Horner's rule: start from the most significant digit (the last cell)
        # and repeatedly shift everything up one base-3 place and add the next
        # cell, e.g. 0 -> 1 -> 5 -> 17 -> 52 for the example above.  Iterating
        # in reverse is what puts cell 0 in the lowest digit.
        position = 0
        for cell in reversed(board):
            position = position * 3 + cell
        # Make room for one bit (* 2) and store the side to move in it.
        return (position << 1) | (0 if turn == BLUE else 1)

    def unhash(self, position: int) -> tuple[list[int], int]:
        """
        Inverse of `hash`: returns (board, side to move).

        Peels digits off from the lowest end, in the reverse order `hash` put
        them in: first the base-2 turn digit, then one base-3 digit per cell.
        `% base` reads the lowest digit and `// base` drops it, just as
        352 % 10 = 2 and 352 // 10 = 35 in decimal.

        Example, 104:
            104 & 1 = 0 -> Blue to move;  104 >> 1 = 52
            52 % 3 = 1, 52 // 3 = 17  -> board[0] = BLUE
            17 % 3 = 2, 17 // 3 = 5   -> board[1] = RED
             5 % 3 = 2,  5 // 3 = 1   -> board[2] = RED
             1 % 3 = 1,  1 // 3 = 0   -> board[3] = BLUE
        """
        # Lowest bit is the side to move (& 1 is % 2); >> 1 (// 2) drops it.
        turn = RED if position & 1 else BLUE
        position >>= 1
        # Cells come out in index order because cell 0 is the lowest digit.
        board = []
        for _ in range(self._n_cells):
            board.append(position % 3)
            position //= 3
        return (board, turn)

    def decode_move(self, move: int) -> tuple[int, int]:
        """
        Inverse of the move encoding: returns (source index, direction).
        """
        return (move >> 2, move & 0b11)

    def get_coord(self, index: int) -> tuple[int, int]:
        return (index // self._cols, index % self._cols)

    def get_index(self, row: int, col: int) -> int:
        return row * self._cols + col
