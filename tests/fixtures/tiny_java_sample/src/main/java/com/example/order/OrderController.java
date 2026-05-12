package com.example.order;

public class OrderController {
    private final OrderService service;
    public OrderController(OrderService service) { this.service = service; }
    public String create(String order) { return service.placeOrder(order); }
}
