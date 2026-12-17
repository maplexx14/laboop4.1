"""Полный запуск: демонстрации №1–3 и сериализация состояния №4."""
from . import integration_demo, lab1_demo, lab2_demo, save_demo


def main() -> None:
    print("\n" + "#" * 72)
    print("# Повторная демонстрация лабораторной №1")
    print("#" * 72)
    lab1_demo.main()
    print("\n" + "#" * 72)
    print("# Повторная демонстрация лабораторной №2")
    print("#" * 72)
    lab2_demo.main()
    print("\n" + "#" * 72)
    print("# Интеграция лабораторной №3")
    print("#" * 72)
    integration_demo.main()
    print("\n" + "#" * 72)
    print("# Сериализация состояния лабораторной №4")
    print("#" * 72)
    save_demo.main()


if __name__ == "__main__":
    main()
