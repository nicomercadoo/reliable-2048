package ar.edu.unrc.game2048;

import java.util.*;

import randoop.CheckRep;

/**
 * Represents the 2048 game board.
 * The board is a square grid of Cells, typically 4x4.
 *
 * Representation Invariants:
 * - grid is a non-null square matrix (rows == cols)
 * - all cells in the grid are non-null (they may be EMPTY)
 * - all cell values are valid per Cell invariants
 * - the board is always in a valid game state
 *
 * Thread-safety: This class is not thread-safe.
 */
public class Board {

    /**
     * Board default number of rows/columns (4 x 4)
     */
    public static final int DEFAULT_SIZE = 4;

    /**
     * Default winning value: when board contains this value, the player wins (2048)
     */
    public static final int DEFAULT_WINNING_VALUE = 2048;

    /**
     * User winning value: when board its created with Board(size, winningValue)
     * constructor
     */
    public final int winningValue;

    /**
     * Board size (i.e., number of rows and columns). Must be > 0.
     */
    private final int size;

    /**
     * Contents of the board: a 2D array of Cells. grid[row][col] represents the
     * cell at (row, col).
     */
    private final Cell[][] grid;

    /**
     * Game accumulated score.
     */
    private int score;

    private RNGStrategy rngStrategy;

    /**
     * Creates a new board of the default size (4x4), default winning value and with
     * two random tiles.
     */
    public Board() {
        this(new RNG(), DEFAULT_SIZE, DEFAULT_WINNING_VALUE);
    }

    /**
     * Creates a new board with a specified size, default winning value and with two
     * random tiles.
     *
     * @param size
     */
    public Board(int size) {
        this(new RNG(), size, DEFAULT_WINNING_VALUE);
    }

    public Board(int size, int winningValue) {
        this(new RNG(), size, winningValue);
    }

    public Board(MockRNG mock) {
        this(mock, DEFAULT_SIZE, DEFAULT_WINNING_VALUE);
    }

    public Board(MockRNG mock, String boardStr) {
        this(mock, boardStr, DEFAULT_WINNING_VALUE);
    }

    /**
     * Creates a new board initialized with the state specified by a board string
     * with default winning value.
     *
     * @param boardStr string representation of the board, e.g. "[0,0,0,0,4,2,0,0,0,0,0,0,2,2,2,2]"
     * @throws IllegalArgumentException if boardStr is invalid, malformed, or violates invariants
     */
    public Board(String boardStr) {
        this(new RNG(), boardStr, DEFAULT_WINNING_VALUE);
    }

    /**
     * Creates a new board initialized with the state specified by a board string
     * and a specified winning value.
     *
     * @param boardStr     string representation of the board
     * @param winningValue winning value of the game
     * @throws IllegalArgumentException if boardStr or winningValue is invalid
     */
    public Board(String boardStr, int winningValue) {
        this(new RNG(), boardStr, winningValue);
    }

    /**
     * Creates a new board initialized with the state specified by a board string,
     * a specified winning value and an RNG strategy.
     *
     * @param rng          RNGStrategy to use for future random tiles
     * @param boardStr     string representation of the board
     * @param winningValue winning value of the game
     * @throws IllegalArgumentException if rng, boardStr or winningValue is invalid
     */
    public Board(RNGStrategy rng, String boardStr, int winningValue) {
        if (rng == null) {
            throw new IllegalArgumentException("RNGStrategy cannot be null");
        }
        if (winningValue <= 0) {
            throw new IllegalArgumentException("Winning value must be positive and not 0: " + winningValue);
        }
        if (!MathUtils.isPowerOfTwo(winningValue)) {
            throw new IllegalArgumentException("Winning value must be a power of two: " + winningValue);
        }

        int[] cellValues = parseBoardString(boardStr);
        int parsedSize = (int) Math.round(Math.sqrt(cellValues.length));

        this.winningValue = winningValue;

        if (!validSize(parsedSize)) {
            throw new IllegalArgumentException("Board size must be greater or equals than "
                    + Math.ceil(Math.sqrt(Math.log(winningValue) / Math.log(2))));
        }

        this.rngStrategy = rng;
        this.size = parsedSize;
        this.grid = new Cell[size][size];
        this.score = 0;

        int index = 0;
        for (int r = 0; r < size; r++) {
            for (int c = 0; c < size; c++) {
                int val = cellValues[index++];
                this.grid[r][c] = (val == 0) ? Cell.EMPTY : new Cell(val);
            }
        }
    }

    /**
     * Static factory method to create a Board from a board string.
     *
     * @param boardStr string representation of the board
     * @return a new Board instance
     */
    public static Board fromString(String boardStr) {
        return new Board(boardStr);
    }

    /**
     * Static factory method to create a Board from a board string with custom winning value.
     *
     * @param boardStr     string representation of the board
     * @param winningValue winning value of the game
     * @return a new Board instance
     */
    public static Board fromString(String boardStr, int winningValue) {
        return new Board(boardStr, winningValue);
    }

    /**
     * Parses a board string into an array of cell values.
     * Format: "[v1,v2,...,vn]"
     *
     * @param boardStr string representation of the board
     * @return array of cell integer values
     * @throws IllegalArgumentException if the format or cell values are invalid
     */
    private static int[] parseBoardString(String boardStr) {
        if (boardStr == null) {
            throw new IllegalArgumentException("Board string cannot be null");
        }
        for (int i = 0; i < boardStr.length(); i++) {
            char ch = boardStr.charAt(i);
            if (ch < ' ' || ch == 127) {
                throw new IllegalArgumentException("Board string contains control character at index " + i);
            }
        }
        String trimmed = boardStr.trim();
        if (!trimmed.startsWith("[") || !trimmed.endsWith("]")) {
            throw new IllegalArgumentException("Board string must start with '[' and end with ']': " + boardStr);
        }
        String inner = trimmed.substring(1, trimmed.length() - 1).trim();
        if (inner.isEmpty()) {
            throw new IllegalArgumentException("Board string cannot be empty: " + boardStr);
        }

        String[] tokens = inner.split(",", -1);
        int totalCells = tokens.length;
        int s = (int) Math.round(Math.sqrt(totalCells));
        if (s * s != totalCells || s <= 0) {
            throw new IllegalArgumentException(
                    "Board string must represent a square grid (length " + totalCells + " is not a perfect square): " + boardStr);
        }

        int[] values = new int[totalCells];
        for (int i = 0; i < totalCells; i++) {
            String token = tokens[i].trim();
            if (token.isEmpty()) {
                throw new IllegalArgumentException("Empty cell value found at index " + i + " in board string: " + boardStr);
            }
            if (!token.matches("0|[1-9][0-9]*")) {
                throw new IllegalArgumentException("Invalid cell value '" + token + "' at index " + i + " in board string: " + boardStr);
            }
            int val;
            try {
                val = Integer.parseInt(token);
            } catch (NumberFormatException e) {
                throw new IllegalArgumentException("Invalid cell value '" + token + "' at index " + i + " in board string: " + boardStr, e);
            }
            if (val != 0 && (val < 2 || !MathUtils.isPowerOfTwo(val))) {
                throw new IllegalArgumentException("Cell value must be 0 or a power of two >= 2: " + val + " at index " + i);
            }
            values[i] = val;
        }

        return values;
    }

    /**
     * Creates a new board of the specified size and specified winning value with
     * two random tiles.
     *
     * @param size         the board size (must be > 0)
     * @param winningValue winning value of the game
     * @throws IllegalArgumentException if size <= 0
     */
    public Board(RNGStrategy rng, int size, int winningValue) {
        if (size <= 0) {
            throw new IllegalArgumentException("Board size must be positive: " + size);
        }
        if (winningValue <= 0) {
            throw new IllegalArgumentException("Winning value must be positive and not 0: " + winningValue);
        }
        if (!MathUtils.isPowerOfTwo(winningValue)) {
            throw new IllegalArgumentException("Winning value must be a power of two: " + winningValue);
        }

        this.winningValue = winningValue;

        if (!validSize(size)) {
            throw new IllegalArgumentException("Board size must be greater or equals than "
                    + Math.ceil(Math.sqrt(Math.log(winningValue) / Math.log(2))));
        }

        this.rngStrategy = rng;
        this.size = size;
        this.grid = new Cell[size][size];
        this.score = 0;
        initializeEmpty();
        addRandomTile();
        addRandomTile();
    }

    /**
     * Copy constructor - creates a deep copy of another board.
     *
     * @param other the board to copy
     */
    public Board(Board other) {
        this.winningValue = other.winningValue;
        this.size = other.size;
        this.grid = new Cell[size][size];
        this.score = other.score;
        this.rngStrategy = other.rngStrategy;
        for (int r = 0; r < size; r++) {
            for (int c = 0; c < size; c++) {
                this.grid[r][c] = other.grid[r][c];
            }
        }
    }


    /**
     * Checks if a value is a valid board size (i.e., a power of two and large
     * enough to reach WINNING_VALUE).
     *
     * @param value the value to check
     * @return true if value is a valid board size, false otherwise
     */
    private boolean validSize(int size) {
        return Math.pow(size, 2) >= Math.log(winningValue) / Math.log(2);
    }

    /**
     * Initializes the board with all EMPTY cells.
     */
    private void initializeEmpty() {
        for (int r = 0; r < size; r++) {
            for (int c = 0; c < size; c++) {
                grid[r][c] = Cell.EMPTY;
            }
        }
    }


    /**
     * Initializes the board with all EMPTY cells.
     */
    public void initializeEmptyTest() {
        initializeEmpty();
    }

    /**
     * Gets the board size (number of rows/columns).
     *
     * @return the board size
     */
    public int getSize() {
        return size;
    }

    /**
     * Gets the current score.
     *
     * @return the score
     */
    public int getScore() {
        return score;
    }

    /**
     * Gets the cell at the specified position.
     *
     * @param row the row index (0-based)
     * @param col the column index (0-based)
     * @return the cell at the specified position
     * @throws IndexOutOfBoundsException if row or col is out of bounds
     */
    public Cell getCell(int row, int col) {
        validatePosition(row, col);
        return grid[row][col];
    }

    /**
     * Sets a cell at the specified position.
     *
     * @param row  the row index (0-based)
     * @param col  the column index (0-based)
     * @param cell the cell to set (must not be null)
     * @throws IndexOutOfBoundsException if row or col is out of bounds
     * @throws IllegalArgumentException  if cell is null
     */
    public void setCell(int row, int col, Cell cell) {
        validatePosition(row, col);
        if (cell == null) {
            throw new IllegalArgumentException("Cell cannot be null");
        }
        grid[row][col] = cell;
    }

    /**
     * Validates that a position is within bounds.
     *
     * @param row the row index
     * @param col the column index
     * @throws IndexOutOfBoundsException if the position is out of bounds
     */
    private void validatePosition(int row, int col) {
        if (row < 0 || row >= size || col < 0 || col >= size) {
            throw new IndexOutOfBoundsException(
                    String.format("Position (%d, %d) is out of bounds for board size %d",
                            row, col, size));
        }
    }

    /**
     * Gets all empty cells on the board.
     *
     * @return a set of positions of all empty cells
     */
    public Set<Position> getEmptyPositions() {
        Set<Position> empty = new HashSet<>();
        for (int r = 0; r < size; r++) {
            for (int c = 0; c < size; c++) {
                if (grid[r][c].isEmpty()) {
                    empty.add(new Position(r, c));
                }
            }
        }
        return empty;
    }

    /**
     * Checks if the board has any empty cells.
     *
     * @return true if there is at least one empty cell
     */
    public boolean hasEmptyCells() {
        return !getEmptyPositions().isEmpty();
    }

    /**
     * Checks if the board is in a winning state.
     * A board is winning if it contains a cell with the WINNING_VALUE (2048).
     *
     * @return true if the board contains 2048
     */
    public boolean isWinningBoard() {
        for (int r = 0; r < size; r++) {
            for (int c = 0; c < size; c++) {
                if (grid[r][c].getValue() == winningValue) {
                    return true;
                }
            }
        }
        return false;
    }

    /**
     * Checks if the board is in a losing state (game over).
     * A board is losing if there are no empty cells AND no adjacent cells
     * (horizontal or vertical) can be merged.
     *
     * @return true if the game is over and the player has lost
     */
    public boolean isLosingBoard() {
        if (hasEmptyCells()) {
            return false;
        }

        // Check for possible merges
        for (int r = 0; r < size; r++) {
            for (int c = 0; c < size; c++) {
                Cell current = grid[r][c];
                // Check right neighbor
                if (c + 1 < size && current.canMergeWith(grid[r][c + 1])) {
                    return false;
                }
                // Check down neighbor
                if (r + 1 < size && current.canMergeWith(grid[r + 1][c])) {
                    return false;
                }
            }
        }
        return true;
    }

    /**
     * Checks if the board is full (no empty cells).
     *
     * @return true if there are no empty cells
     */
    public boolean isFull() {
        return !hasEmptyCells();
    }

    // ==================== MOVE OPERATIONS (WITH DESIGN PROBLEMS) ====================

    /**
     * Moves all tiles upward.
     *
     * @return true if the board changed, false otherwise
     */
    public boolean moveUp() {
        Board previous = new Board(this);

        // For each column, slide up
        for (int col = 0; col < size; col++) {
            // Create a list of cells from top to bottom
            List<Cell> column = new ArrayList<>();
            for (int row = 0; row < size; row++) {
                column.add(grid[row][col]);
            }

            List<Cell> nonEmpty = removeEmptyCells(column);
            List<Cell> merged = mergeAdjacentEqualsCells(nonEmpty);
            padWithEmptyCells(merged);

            // Put back into the column
            for (int row = 0; row < size; row++) {
                grid[row][col] = merged.get(row);
            }
        }

        boolean moved = !this.equals(previous);
        if (moved) {
            addRandomTile(); // Add new random tile after successful move
        }
        return moved;
    }

    /**
     * Moves all tiles downward.
     *
     * @return true if the board changed, false otherwise
     */
    public boolean moveDown() {
        Board previous = new Board(this);

        // For each column, slide down
        for (int col = 0; col < size; col++) {
            // Create a list of cells from bottom to top (reverse order)
            List<Cell> column = new ArrayList<>();
            for (int row = size - 1; row >= 0; row--) {
                column.add(grid[row][col]);
            }

            List<Cell> nonEmpty = removeEmptyCells(column);
            List<Cell> merged = mergeAdjacentEqualsCells(nonEmpty);
            padWithEmptyCells(merged);

            // Put back into the column (reverse back to original order)
            for (int row = size - 1; row >= 0; row--) {
                grid[row][col] = merged.get(size - 1 - row);
            }
        }

        boolean moved = !this.equals(previous);
        if (moved) {
            addRandomTile(); // Add new random tile after successful move
        }
        return moved;
    }

    /**
     * Moves all tiles left.
     *
     * @return true if the board changed, false otherwise
     */
    public boolean moveLeft() {
        Board previous = new Board(this);

        // For each row, slide left
        for (int row = 0; row < size; row++) {
            // Create a list of cells from left to right
            List<Cell> rowList = new ArrayList<>();
            for (int col = 0; col < size; col++) {
                rowList.add(grid[row][col]);
            }

            List<Cell> nonEmpty = removeEmptyCells(rowList);
            List<Cell> merged = mergeAdjacentEqualsCells(nonEmpty);
            padWithEmptyCells(merged);

            // Put back into the row
            for (int col = 0; col < size; col++) {
                grid[row][col] = merged.get(col);
            }
        }

        boolean moved = !this.equals(previous);
        if (moved) {
            addRandomTile(); // Add new random tile after successful move
        }
        return moved;
    }

    /**
     * Moves all tiles right.
     *
     * @return true if the board changed, false otherwise
     */
    public boolean moveRight() {
        Board previous = new Board(this);

        // For each row, slide right
        for (int row = 0; row < size; row++) {
            // Create a list of cells from right to left (reverse order)
            List<Cell> rowList = new ArrayList<>();
            for (int col = size - 1; col >= 0; col--) {
                rowList.add(grid[row][col]);
            }

            List<Cell> nonEmpty = removeEmptyCells(rowList);
            List<Cell> merged = mergeAdjacentEqualsCells(nonEmpty);
            padWithEmptyCells(merged);

            // Put back into the row (reverse back to original order)
            for (int col = size - 1; col >= 0; col--) {
                grid[row][col] = merged.get(size - 1 - col);
            }
        }

        boolean moved = !this.equals(previous);
        if (moved) {
            addRandomTile(); // Add new random tile after successful move
        }
        return moved;
    }

    /**
     * Merge adjacent cells in the list that have equal values.
     *
     * @param nonEmpty a list of non-empty cells
     * @return a new list of cells after merging
     */
    private List<Cell> mergeAdjacentEqualsCells(List<Cell> nonEmpty) {
        List<Cell> merged = new ArrayList<>();
        int i = 0;
        while (i < nonEmpty.size()) {
            if (i + 1 < nonEmpty.size() &&
                    nonEmpty.get(i).canMergeWith(nonEmpty.get(i + 1))) {
                Cell mergedCell = nonEmpty.get(i).mergeWith(nonEmpty.get(i + 1));
                merged.add(mergedCell);
                score += mergedCell.getValue();
                i += 2;
            } else {
                merged.add(nonEmpty.get(i));
                i++;
            }
        }
        return merged;
    }

    /**
     * Removes all EMPTY cells from the given list of cells.
     *
     * @param rowList a list of cells
     * @return a new list containing only non-empty cells
     */
    private List<Cell> removeEmptyCells(List<Cell> rowList) {
        List<Cell> nonEmpty = new ArrayList<>();
        for (Cell cell : rowList) {
            if (!cell.isEmpty()) {
                nonEmpty.add(cell);
            }
        }
        return nonEmpty;
    }

    /**
     * Pads the list of merged cells with EMPTY cells until it reaches the board
     * size.
     *
     * @param merged a list of merged cells
     */
    private void padWithEmptyCells(List<Cell> merged) {
        while (merged.size() < size) {
            merged.add(Cell.EMPTY);
        }
    }

    // ==================== RANDOM TILE ADDITION (PRIVATE) ====================

    /**
     * Adds a random tile (2 or 4) to a random empty cell.
     * This method is private to maintain encapsulation - tiles are only added
     * during initialization or after successful moves.
     *
     * @return true if a tile was added, false if the board was full
     */
    private boolean addRandomTile() {
        Set<Position> empty = getEmptyPositions();
        if (empty.isEmpty()) {
            return false;
        }

        // Choose random position
        int randomIndex = (int) (rngStrategy.getRandom() * empty.size());
        Position pos = empty.stream().skip(randomIndex).findFirst().get();

        // 90% chance of 2, 10% chance of 4 (standard 2048 rules)
        int value = rngStrategy.getRandom() < 0.9 ? 2 : 4;
        grid[pos.row][pos.col] = new Cell(value);

        return true;
    }

    // ==================== UTILITY METHODS ====================

    /**
     * Checks if this board is structurally identical to another.
     * Uses deep equality including score.
     *
     * @param o the object to compare
     * @return true if the boards are identical
     */
    @Override
    public boolean equals(Object o) {
        if (this == o)
            return true;
        if (o == null || getClass() != o.getClass())
            return false;
        Board board = (Board) o;
        return size == board.size &&
                score == board.score &&
                winningValue == board.winningValue &&
                Arrays.deepEquals(grid, board.grid);
    }

    @Override
    public int hashCode() {
        return Objects.hash(size, Arrays.deepHashCode(grid), score);
    }

    /**
     * Returns a string representation of the board.
     * The board is displayed in a grid format with the current score.
     */
    @Override
    public String toString() {
        StringBuilder sb = new StringBuilder();
        sb.append("Score: ").append(score).append("\n");
        for (int r = 0; r < size; r++) {
            sb.append("+");
            for (int c = 0; c < size; c++) {
                sb.append("-----+");
            }
            sb.append("\n|");
            for (int c = 0; c < size; c++) {
                String val = grid[r][c].isEmpty() ? "     " : String.format("%5d", grid[r][c].getValue());
                sb.append(val).append("|");
            }
            sb.append("\n");
        }
        sb.append("+");
        for (int c = 0; c < size; c++) {
            sb.append("-----+");
        }
        sb.append("\n");
        return sb.toString();
    }

    /**
     * Returns a string representation of the board in list format,
     * e.g., "[0,0,0,0,4,2,0,0,0,0,0,0,2,2,2,2]".
     *
     * @return the string representation of the board cells
     */
    public String toBoardString() {
        StringBuilder sb = new StringBuilder();
        sb.append("[");
        for (int r = 0; r < size; r++) {
            for (int c = 0; c < size; c++) {
                if (r > 0 || c > 0) {
                    sb.append(",");
                }
                sb.append(grid[r][c].getValue());
            }
        }
        sb.append("]");
        return sb.toString();
    }

    // ==================== REPRESENTATION CORRECTNESS METHODS ====================

    /**
    * Representation invariant check for the Board class.
    * This method checks that the board's internal state is consistent
    * and valid according to the representation invariants.
    * Specifically, it checks:
    *   <ul>
    *       <li> the {@link #size} is positive, </li>
    *       <li> the {@link #size} is valid for the winning value, </li>
    *       <li> the {@link #winningValue} is a power of two, </li>
    *       <li> the {@link #grid} is non-null. </li>
    *       <li> the {@link #grid} is a square matrix (rows == cols), </li>
    *       <li> all cells in the {@link #grid} are non-null, </li>
    *       <li> all cell values are valid per {@link Cell} invariants. </li>
    *   </ul>
    *
    * @return <code>true</code> if the representation invariants hold, false otherwise.
    */
    @CheckRep
    public boolean repOK() {
        if (size <= 0) {
            return false;
        }
        if (!validSize(size)) {
            return false;
        }
        if (winningValue <= 0 || !MathUtils.isPowerOfTwo(winningValue)) {
            return false;
        }
        if (grid == null || grid.length != size) {
            return false;
        }
        for (int r = 0; r < size; r++) {
            if (grid[r] == null || grid[r].length != size) {
                return false;
            }
            for (int c = 0; c < size; c++) {
                if (grid[r][c] == null || !grid[r][c].repOK()) {
                    return false;
                }
            }
        }
        if (score < 0) {
            return false;
        }
        return true;
    }

    // ==================== INNER CLASSES ====================



    /**
     * Represents a position on the board.
     */
    public static class Position {
        public final int row;
        public final int col;

        public Position(int row, int col) {
            this.row = row;
            this.col = col;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o)
                return true;
            if (o == null || getClass() != o.getClass())
                return false;
            Position position = (Position) o;
            return row == position.row && col == position.col;
        }

        @Override
        public int hashCode() {
            return Objects.hash(row, col);
        }

        @Override
        public String toString() {
            return "(" + row + ", " + col + ")";
        }
    }

    public boolean isEmpty() {
        for (int i = 0; i < grid.length; i++) {
            for (int j = 0; j < grid[0].length; j++) {
                if (!grid[i][j].equals(Cell.EMPTY))
                    return false;
            }
        }
        return true;
    }
}
