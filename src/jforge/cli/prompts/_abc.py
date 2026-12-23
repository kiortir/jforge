from abc import ABC, abstractmethod


class Prompt[T](ABC):

    def ask_input(self, question):
        result = question.ask()

        if result is None:
            raise KeyboardInterrupt

        return result

    @abstractmethod
    def ask(self) -> T:
        raise NotImplementedError
