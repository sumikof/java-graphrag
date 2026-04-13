package fixtures;

public class FixtureMain {
    public static void main(String[] args) {
        System.out.println("fixture main");
    }

    public void helper() {
        // 補助メソッド。main がある場合 resolver はこれを選ばない
    }
}
