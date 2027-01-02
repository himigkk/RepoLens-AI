function total(order) {
  return order.lines.length;
}
console.log(total({ items: [] }));
