package ar.edu.unrc.game2048;

import java.util.Scanner;

/**
 * Command-line interface for the 2048 game.
 *
 * This class handles user input and displays the board state.
 * It demonstrates how to use the Board class and its methods.
 */
public class MainCLI {

    private final Board board;
    private final Scanner scanner;

    public MainCLI() {
        this.scanner = new Scanner(System.in);

        System.out.print("Enter a board size: ");
        String rawSizeInput = this.scanner.nextLine();
        String sizeInput = rawSizeInput.trim();

        if (sizeInput.startsWith("[")) {
            System.out.print("Enter a winning value: ");
            String winningValueInput = this.scanner.nextLine().trim();
            int winningValue = winningValueInput.isEmpty()
                ? Board.DEFAULT_WINNING_VALUE
                : Integer.parseInt(winningValueInput);
            this.board = new Board(rawSizeInput, winningValue);
        } else {
            System.out.print("Enter a winning value: ");
            String winningValueInput = this.scanner.nextLine().trim();

            int size = sizeInput.isEmpty()
                ? Board.DEFAULT_SIZE
                : Integer.parseInt(sizeInput);

            int winningValue = winningValueInput.isEmpty()
                ? Board.DEFAULT_WINNING_VALUE
                : Integer.parseInt(winningValueInput);

            this.board = new Board(size, winningValue);
        }
    }

    public MainCLI(String initialBoardStr) {
        this(initialBoardStr, Board.DEFAULT_WINNING_VALUE);
    }

    public MainCLI(String initialBoardStr, int winningValue) {
        this.scanner = new Scanner(System.in);
        this.board = new Board(initialBoardStr, winningValue);
    }

    /**
     * Main game loop.
     */
    public void play() {
        System.out.println("=== 2048 Game ===");
        System.out.println(
            "Controls: W(up), S(down), A(left), D(right), Q(quit)"
        );
        System.out.println();

        assert board.repOK() : "Invariante violado al inicializar el tablero";

        while (true) {
            displayBoard();

            if (board.isWinningBoard()) {
                System.out.println(
                    "🎉 Congratulations! You reached " +
                        board.winningValue +
                        "! 🎉"
                );
                System.out.println("You can continue playing or quit.");
            }

            if (board.isLosingBoard()) {
                System.out.println("💀 Game Over! No more moves available. 💀");
                System.out.println("Final score: " + board.getScore());
                break;
            }

            System.out.print("Enter move: ");
            String input = scanner.nextLine().trim().toUpperCase();

            if (input.equals("Q")) {
                System.out.println(
                    "Thanks for playing! Final score: " + board.getScore()
                );
                break;
            }

            boolean moved = false;
            switch (input) {
                case "W":
                    moved = board.moveUp();
                    break;
                case "S":
                    moved = board.moveDown();
                    break;
                case "A":
                    moved = board.moveLeft();
                    break;
                case "D":
                    moved = board.moveRight();
                    break;
                default:
                    System.out.println("Invalid input! Use W, A, S, D, or Q.");
                    continue;
            }

            assert board.repOK() : "Invariante violado tras intentar mover: " +
                input;

            if (moved) {
                System.out.println("Tile moved!");
            } else {
                System.out.println(
                    "No tiles moved. Try a different direction."
                );
            }

            System.out.println();
        }

        scanner.close();
    }

    /**
     * Displays the current board state.
     */
    private void displayBoard() {
        System.out.println(board);
    }

    public static void main(String[] args) {
        MainCLI game;
        try {
            if (args.length == 0) {
                game = new MainCLI();
            } else if (args.length == 1) {
                game = new MainCLI(args[0]);
            } else {
                int winningValue = Integer.parseInt(args[1].trim());
                game = new MainCLI(args[0], winningValue);
            }
        } catch (IllegalArgumentException e) {
            System.out.println("Invalid board rejected: " + e.getMessage());
            return;
        }
        game.play();
    }
}
