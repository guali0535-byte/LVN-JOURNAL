from sqlalchemy import Column, Integer, String, Float, DateTime, Numeric
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Trade(Base):
    __tablename__ = 'trades'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(DateTime, nullable=False)
    pair = Column(String(50), nullable=False)
    type_ = Column(String(20), nullable=False)
    entry_price = Column(Numeric(10, 4), nullable=False)
    exit_price = Column(Numeric(10, 4))
    volume = Column(Integer)
    stop_loss = Column(Numeric(10, 4))
    take_profit = Column(Numeric(10, 4))
    pnl = Column(Numeric(10, 2), nullable=False)
    commission = Column(Float)
    slippage = Column(Float)
    reason = Column(String(500))
    notes = Column(String(1000))
    screenshot_url = Column(String(500))
    created_at = Column(DateTime, default=datetime.utcnow)
