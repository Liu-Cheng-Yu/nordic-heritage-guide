"""旅遊和歷史攻略助手系統（北歐五國）後端套件。

分層對應 Package Diagram：
    Presentation Layer  -> static/（TouristUI、AudioMapView、AdminUI）＋ server.py（HTTP 介面）
    Business Layer      -> app/workflow.py（TourGuide_Workflow）
                           app/domain.py（Heritage_Domain）
    Data Layer          -> app/entities.py（Domain_Entities）
                           app/repository.py、app/adapters.py（Data_And_AI_Integration）
"""
