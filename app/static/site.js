if (document.querySelector('#poll')) setTimeout(() => location.reload(), 2500);
document.querySelectorAll('canvas[data-values]').forEach((canvas, i) => {
  const values = JSON.parse(canvas.dataset.values);
  const line = i === 2;
  new Chart(canvas, {
    type: line ? 'line' : 'bar',
    data: {labels: values.map(d => d[0]), datasets: [{
      data: values.map(d => d[1]), borderRadius: 6, maxBarThickness: 64,
      backgroundColor: line ? '#dbf4ee' : i ? '#4062c4' : '#118c79',
      borderColor: '#087967', fill: true, tension: .22, pointRadius: 2
    }]},
    options: {maintainAspectRatio: false, animation: false, plugins: {legend: {display: false}},
      scales: {y: {beginAtZero: true}, x: {ticks: {maxTicksLimit: 12}}}}
  });
});
