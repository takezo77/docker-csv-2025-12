function calculate() {
    const asin = document.getElementById('asin').value;
    const price = document.getElementById('price').value;
    const cost = document.getElementById('cost').value;

    fetch('/calc', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({ asin, price, cost })
    })
    .then(response => response.json())
    .then(data => {
        document.getElementById('result').textContent = JSON.stringify(data, null, 2);
    })
    .catch(err => {
        document.getElementById('result').textContent = 'Error: ' + err;
    });
}
