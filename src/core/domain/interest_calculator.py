class InterestCalculator:
    @staticmethod
    def calculate_simple_interest(principal: float, rate: float, months: int) -> float:
        if principal <= 0 or months <= 0:
            raise ValueError("El monto y los meses deben ser positivos.")
        return round(principal * (rate / 100) * (months / 12), 2)
