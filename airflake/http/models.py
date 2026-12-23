class RouteData:
    def __init__(self, pathname: str, endpoint: callable, methods: list[str]):
        self.pathname: str = pathname
        self.endpoint: callable = endpoint
        self.methods: list[str] = methods