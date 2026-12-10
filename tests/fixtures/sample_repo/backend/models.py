class Base:
    pass


class User(Base):
    __tablename__ = "users"
    id: int


class Invoice(Base):
    __tablename__ = "invoices"
    id: int
