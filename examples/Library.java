// A tiny library that keeps track of book titles.
import java.util.ArrayList;

public class Library {
    // Every library keeps a list of book titles.
    private ArrayList<String> titles = new ArrayList<>();

    // Add a title, but only if it is not blank.
    public void addBook(String title) {
        if (title.isEmpty()) {
            System.out.println("A book needs a title!");
        } else {
            titles.add(title);
        }
    }

    // Count how many titles start with a given letter.
    public int countByLetter(String letter) {
        int count = 0;
        for (String title : titles) {
            if (title.startsWith(letter)) {
                count = count + 1;
            }
        }
        return count;
    }

    public static void main(String[] args) {
        Library library = new Library();
        library.addBook("Charlotte's Web");
        library.addBook("Matilda");
        System.out.println("We have " + library.countByLetter("M") + " books starting with M.");
    }
}
